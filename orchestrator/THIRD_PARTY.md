# Third-party and repository boundary notes

This integration intentionally keeps the three codebases at process and repository boundaries:

| Component | License in its repository | Integration boundary |
|---|---|---|
| This media factory | MIT | Product/media source and orchestrator CLI |
| DeepSeek Harness | MIT | External `dsh --profile headless` control-plane process |
| Pencil2D | GNU GPL v2 | External `pencil2d` executable invoked through argv |

Do not copy Pencil2D source into this MIT repository or link its C++ libraries directly into the
orchestrator without first deciding the resulting distribution model and satisfying the GPL. The
current adapter communicates through command-line arguments, files, exit status, and logs.

A container image that redistributes Pencil2D must include the license, corresponding-source offer or
source as required, copyright notices, and any other obligations applicable to the exact build and
distribution. Model/media API terms and generated-asset rights remain separate concerns and must be
recorded in artifact provenance.

This file is an engineering boundary note, not legal advice. Review the final distribution and hosted
service model before commercial release.
