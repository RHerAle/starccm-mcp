# Publishing a version

`.github/workflows/release.yml` does the work when a tag `v*` is pushed: it runs the tests, builds the package, uploads it
to [PyPI](https://pypi.org) and adds it to the [MCP registry](https://registry.modelcontextprotocol.io). No password or token
is stored: PyPI and the registry trust the workflow itself.

## Once, before the first version

1. Create an account on PyPI and turn on two-factor authentication.
2. In the sidebar of your PyPI account, open *Publishing* and add a pending publisher for GitHub with these values. It does
   not reserve the name: the project is created with the first upload.

   | Field | Value |
   |---|---|
   | PyPI project name | `starccm-mcp` |
   | Owner | `RHerAle` |
   | Repository name | `starccm-mcp` |
   | Workflow name | `release.yml` |
   | Environment name | `pypi` |

3. In GitHub, open *Settings > Environments* of the repository and create the environment `pypi`. Adding yourself as a
   required reviewer makes GitHub ask you before each upload.

## Each version

1. Put the new version in `pyproject.toml` and twice in `server.json`. A test checks that the three agree.
2. Merge it, and wait until the tests pass on `main`.
3. Push the tag:

   ```bash
   git switch main
   git pull
   git tag v0.1.0
   git push origin v0.1.0
   ```

4. Follow the run in the *Actions* tab. PyPI never accepts the same version twice, so a mistake needs a new number.

After the first version, change the installation in the README: `uvx starccm-mcp` takes the place of
`uvx --from git+https://github.com/RHerAle/starccm-mcp starccm-mcp`.
