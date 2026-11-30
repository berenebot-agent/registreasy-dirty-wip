# Contributing

Thanks for helping. Bug reports, fixes and small improvements are all welcome.

## Before you start

For anything bigger than a bug fix, please open an issue first. Registreasy deliberately stays small, so it's worth agreeing on the idea before you write the code.

Report security problems privately. See [SECURITY.md](SECURITY.md).

## Making a change

1. Fork the repository and create a branch from `main`.
2. Make your change. Keep it focused: one fix or feature per pull request.
3. Run the unit tests:

   ```bash
   bash tests/run-tests.sh
   ```

4. If your change touches Nginx, auth, the entrypoint or the HTTP API, also run the smoke tests against a local container:

   ```bash
   export PUSH_PASSWORD=test-push PULL_PASSWORD=test-pull
   docker compose up -d --build
   SMOKE_ENDPOINT=http://127.0.0.1:5000 bash tests/run-tests.sh smoke
   docker compose down
   ```

5. Update `README.md` if you changed behaviour, configuration or an endpoint.
6. Open a pull request that explains what changed and why. CI must pass before it can be merged.

## Guidelines

- `inventory.py` uses the Python standard library only. Please don't add dependencies.
- The web page has no build step. Keep it plain HTML, CSS and JavaScript.
- Add or update tests for behaviour you change, especially anything about permissions or sessions.

## License

By contributing, you agree that your contributions are licensed under the [GNU AGPL v3.0](LICENSE), the same license as the project.
