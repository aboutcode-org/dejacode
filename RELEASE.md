# Release instructions for `DejaCode`

## Automated release workflow

- Create a new `release-x.x.x` branch
- Update the version in:
  - `pyproject.toml`
  - `dejacode/__init__.py`
  - `compose.yml` and `compose.demo.yml` (the `ghcr.io/aboutcode-org/dejacode:vx.x.x` image tag)
  - `CHANGELOG.rst` (set date)
- Refresh `uv.lock` with `uvx uv lock` and check it with `uvx uv lock --check`
- Update the `PYTHON_IMAGE` version and digest in `Dockerfile` for the base image
  security fixes: `docker buildx imagetools inspect python:<version>-slim-trixie`
- Commit and push this branch
- Create a PR and merge once approved
- Tag and push that tag. This will trigger the `create-github-release.yml`
  and `publish-docker-image.yml` GitHub workflows:

  ```sh
  VERSION=vx.x.x  # <- Set the new version here
  git tag -a $VERSION -m ""
  git push origin $VERSION
  ```

- Review the GitHub release created by the workflow at
  <https://github.com/aboutcode-org/dejacode/releases/>
