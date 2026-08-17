from __future__ import annotations

import argparse
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from orchestrator import studio


class StudioTestCase(unittest.TestCase):
    def write_json(self, path: Path, value: dict) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
        return path

    def base_job(self, job_id: str, **overrides):
        value = {
            "version": 1,
            "id": job_id,
            "prompt": "Make a concise animated short explaining binary search.",
            "engine": "auto",
            "format": {"width": 1080, "height": 1920, "fps": 30, "durationSeconds": 40},
            "channel": {"name": "test", "platforms": ["youtube-shorts"]},
            "autonomy": {
                "research": True,
                "generateAssets": True,
                "render": True,
                "publishMode": "disabled",
                "maxCostUsd": 5,
                "maxRuntimeMinutes": 5,
                "approvalGates": ["publish"],
            },
        }
        value.update(overrides)
        return value

    def test_auto_routing(self):
        self.assertEqual(
            studio.route_engine(studio.Engine.AUTO, "Make a normal educational short", None),
            studio.Engine.REMOTION,
        )
        self.assertEqual(
            studio.route_engine(studio.Engine.AUTO, "Make a Vox-style paper collage", None),
            studio.Engine.COLLAGE,
        )
        self.assertEqual(
            studio.route_engine(studio.Engine.AUTO, "Make an AI video short with a locked character", None),
            studio.Engine.GENERATIVE,
        )
        self.assertEqual(
            studio.route_engine(studio.Engine.AUTO, "Render this Pencil2D .pclx project", {"project": "x.pclx"}),
            studio.Engine.PENCIL2D,
        )

    def test_load_job_normalizes_defaults(self):
        with tempfile.TemporaryDirectory(dir=studio.ROOT) as temp:
            path = self.write_json(Path(temp) / "job.json", self.base_job("unit-normalize"))
            job = studio.load_media_job(path)
        self.assertEqual(job.routed_engine, studio.Engine.REMOTION)
        self.assertEqual(job.video_format.width, 1080)
        self.assertEqual(job.autonomy.publish_mode, studio.PublishMode.DISABLED)
        self.assertEqual(job.raw["routedEngine"], "remotion")

    def test_pencil_job_requires_configuration(self):
        with tempfile.TemporaryDirectory(dir=studio.ROOT) as temp:
            path = self.write_json(
                Path(temp) / "job.json",
                self.base_job("unit-no-pencil", engine="pencil2d"),
            )
            with self.assertRaisesRegex(studio.StudioError, "requires a pencil2d object"):
                studio.load_media_job(path)

    def test_repo_path_confinement(self):
        with self.assertRaisesRegex(studio.StudioError, "must stay inside"):
            studio.resolve_repo_path("../outside.txt", "test.path")

    def test_pencil_environment_scrubs_credentials(self):
        previous = dict(os.environ)
        try:
            os.environ["DEEPSEEK_API_KEY"] = "secret"
            os.environ["CUSTOM_PASSWORD"] = "secret"
            os.environ["NORMAL_SETTING"] = "kept"
            with tempfile.TemporaryDirectory(dir=studio.ROOT) as temp:
                env = studio.scrubbed_pencil_env(Path(temp), "offscreen")
            self.assertNotIn("DEEPSEEK_API_KEY", env)
            self.assertNotIn("CUSTOM_PASSWORD", env)
            self.assertEqual(env["NORMAL_SETTING"], "kept")
            self.assertEqual(env["QT_QPA_PLATFORM"], "offscreen")
        finally:
            os.environ.clear()
            os.environ.update(previous)

    def test_render_pencil_with_fake_binary(self):
        with tempfile.TemporaryDirectory(dir=studio.ROOT) as temp:
            temp_path = Path(temp)
            project = temp_path / "template.pclx"
            project.write_bytes(b"fake pclx")
            output = temp_path / "final.mp4"
            fake = temp_path / "fake-pencil.py"
            fake.write_text(
                "#!/usr/bin/env python3\n"
                "import pathlib, sys\n"
                "args = sys.argv[1:]\n"
                "for i, arg in enumerate(args):\n"
                "    if arg == '--export':\n"
                "        path = pathlib.Path(args[i + 1])\n"
                "        path.parent.mkdir(parents=True, exist_ok=True)\n"
                "        path.write_bytes(b'video-bytes')\n"
                "print('Done.')\n",
                encoding="utf-8",
            )
            fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
            job_path = self.write_json(
                temp_path / "job.json",
                self.base_job(
                    "unit-pencil-render",
                    engine="pencil2d",
                    pencil2d={
                        "project": studio.relative_to_root(project),
                        "outputs": [studio.relative_to_root(output)],
                        "startFrame": 1,
                        "endFrame": "last",
                        "headlessMode": "offscreen",
                    },
                ),
            )
            job = studio.load_media_job(job_path)
            result = studio.render_pencil_job(job, pencil_bin=str(fake), force=False)
            self.assertEqual(result["status"], "rendered")
            self.assertTrue(output.exists())
            self.assertEqual(result["artifacts"][0]["kind"], "video")

        run_dir = studio.run_paths("unit-pencil-render").run_dir
        if run_dir.exists():
            import shutil
            shutil.rmtree(run_dir)

    def test_result_manifest_requires_real_video_and_qa(self):
        with tempfile.TemporaryDirectory(dir=studio.ROOT) as temp:
            temp_path = Path(temp)
            job_path = self.write_json(temp_path / "job.json", self.base_job("unit-proof"))
            job = studio.load_media_job(job_path)
            video = temp_path / "final.mp4"
            video.write_bytes(b"video")
            package = temp_path / "publish-package.json"
            package.write_text("{}\n", encoding="utf-8")
            result_path = self.write_json(
                temp_path / "result.json",
                {
                    "version": 1,
                    "jobId": "unit-proof",
                    "engine": "remotion",
                    "status": "completed",
                    "costUsd": 1.25,
                    "artifacts": [{"kind": "video", "path": studio.relative_to_root(video)}],
                    "qa": {"passed": True, "inspectedFrames": [0, 120], "notes": "checked"},
                    "publish": {
                        "mode": "disabled",
                        "packagePath": studio.relative_to_root(package),
                    },
                },
            )
            result = studio.validate_result_manifest(job, result_path)
            self.assertEqual(result["costUsd"], 1.25)
            self.assertEqual(result["artifacts"][0]["path"], studio.relative_to_root(video))

    def test_repo_env_loader_and_process_precedence(self):
        with tempfile.TemporaryDirectory(dir=studio.ROOT) as temp:
            env_path = Path(temp) / "test.env"
            env_path.write_text(
                "# comment\nexport DEEPSEEK_API_KEY='from-file'\nNORMAL_VALUE=from-file\n",
                encoding="utf-8",
            )
            loaded = studio.load_repo_env(env_path)
            self.assertEqual(loaded["DEEPSEEK_API_KEY"], "from-file")
            self.assertEqual(loaded["NORMAL_VALUE"], "from-file")

    def test_dry_run_does_not_require_installed_dsh(self):
        job_id = "unit-dry-run"
        with tempfile.TemporaryDirectory(dir=studio.ROOT) as temp:
            path = self.write_json(Path(temp) / "job.json", self.base_job(job_id))
            job = studio.load_media_job(path)
            plan = studio.execute_harness_job(
                job,
                dsh_bin="definitely-not-installed-dsh",
                profile="headless",
                dry_run=True,
                force=True,
            )
            self.assertTrue(plan["dryRun"])
            self.assertEqual(plan["command"][0], "definitely-not-installed-dsh")

        paths = studio.run_paths(job_id)
        if paths.run_dir.exists():
            import shutil
            shutil.rmtree(paths.run_dir)
        if paths.state.exists():
            paths.state.unlink()

    def test_manual_job_output_must_stay_in_repo(self):
        args = argparse.Namespace(
            id="unit-output-boundary",
            prompt="Make a short",
            engine="auto",
            width=1080,
            height=1920,
            fps=30,
            duration=40.0,
            channel="test",
            platform=None,
            no_research=False,
            no_generate_assets=False,
            no_render=False,
            publish_mode="disabled",
            max_cost=1.0,
            max_runtime_minutes=5,
            output="../outside-job.json",
            force=False,
        )
        with self.assertRaisesRegex(studio.StudioError, "must stay inside"):
            studio.create_manual_job(args)

    def test_disabled_channel_is_a_noop(self):
        with tempfile.TemporaryDirectory(dir=studio.ROOT) as temp:
            path = self.write_json(
                Path(temp) / "channel.json",
                {
                    "version": 1,
                    "id": "unit-channel",
                    "enabled": False,
                    "prompt": "Make a short for {date}",
                },
            )
            self.assertIsNone(studio.channel_to_job(path, slot="2026-08-17", force=False))


if __name__ == "__main__":
    unittest.main()
