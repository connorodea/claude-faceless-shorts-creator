# Kubernetes scheduler

`cronjob.yaml` is a safe reference manifest: both the CronJob and the checked-in channel are disabled.
Before enabling it:

1. Build an image with Python 3.10+, Node/Remotion dependencies, `ffmpeg`, `ffprobe`, DeepSeek
   Harness (`dsh`), Pencil2D, the Qt offscreen plugin or Xvfb, and any optional collage dependencies.
2. Create a PVC named `autonomous-animation-workspace` containing a checked-out copy of this repo.
3. Create a local `.env.production` containing only the keys the selected channel needs, then
   mount it as one Secret file. This matches the existing media tools and avoids relying on ambient
   child-process credentials that Harness intentionally scrubs:

   ```bash
   kubectl create secret generic autonomous-animation-env \
     --from-file=env=.env.production
   ```

   The Secret volume is mounted read-only at `/workspace/.env`. Never bake this file into the image
   or persist it in Git.

4. Copy `orchestrator/channels/example.json`, set a production ID/brief/budget, and set
   `enabled: true`.
5. Point the CronJob command at that file, set the intended schedule/time zone, and change
   `spec.suspend` to `false`.
6. Add an artifact uploader or persistent object-storage mount before relying on render retention.

Use one PVC/worktree per concurrently running channel. `concurrencyPolicy: Forbid` prevents duplicate
runs for one CronJob, while the orchestrator's slot-derived job ID protects against repeated delivery
of the same scheduled event.
