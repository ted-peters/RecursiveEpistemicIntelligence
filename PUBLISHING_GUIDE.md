# Releasing REI

The public [GitHub repository](https://github.com/ted-peters/RecursiveEpistemicIntelligence) is the source for the Mac launchers, Docker builds and [Hugging Face demo](https://huggingface.co/spaces/tedpeters/RecursiveEpistemicIntelligence).

## Before merging

1. Start a release branch from current public main. Review the file list and preserve executable permissions on Mac launchers. Keep local memory, model caches, private evaluation packages, signing material, credentials and unpublished grading keys out of the release.
2. Check the software version in the package, citation, local UI, server, Docker image label, documentation and Space. The citation file's format version is separate.
3. Use Python 3.13 and Node.js 22 for the complete public regression suite. Install with `python -m pip install .`, then run `python -m unittest discover -s tests -v`. Check the independent trial with `python -m research.standalone_eval.uncertainty_trial`. Repeating a published evaluation checks reproducibility only.
4. Test both Compose files. For a check without a model download, start the regular service with `docker compose up --no-deps --build --wait rei`, then use `docker compose -f compose.independent.yaml up --build --wait` and run `python tests/docker_smoke.py`. Stop the test stacks without deleting model volumes.
5. Build the public demo with `python space-static/build.py PATH_TO_EMPTY_DIRECTORY`. It copies a fixed list of assets. The complete project and chat server do not belong in the Space.

## After merging

Check that the release commit is on main and its regression checks pass. The [Space workflow](https://github.com/ted-peters/RecursiveEpistemicIntelligence/actions/workflows/publish-huggingface.yml) publishes relevant main changes using the configured trusted publisher. Inspect the deployed revision and try both division orders, the subgroup slider and the evidence graph. See [deployment setup](docs/HUGGINGFACE_LAUNCH.md) if the publisher requires attention.

Use [the Mac update guide](STANDALONE_AI.md#updating-rei-on-a-mac) and check the running version at `/health`. Tag the verified revision, publish the release notes and keep the earlier version available.
