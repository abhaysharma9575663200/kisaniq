# Contributing to KisanIQ

Thank you for helping. Code, bug reports, translations and knowledge of farming or
mandis are all useful.

## Report a bug or suggest something

Open an issue. For a bug, say what you did, what you expected and what happened.
Never put real farmer names, phone numbers or keys in an issue.

Found a security problem? Do not open a public issue. Use **Security > Report a
vulnerability** on GitHub.

## Change the code

1. For anything large, open an issue first so we can agree on it.
2. Fork the repository and make a branch.
3. Set it up as the [README](README.md) shows, and make your change.
4. Start the app and check the pages you touched.
5. If you changed `app/core/models.py`, add a migration (see [DEPLOY.md](DEPLOY.md)).
6. Open a pull request that says what changed and how you checked it.

`journey_test.py` clicks through the site as a farmer would. It needs
`pip install playwright`, `playwright install chromium`, and the app running on port 8000.

## Rules of the project

- Show a price range and how sure we are, never a single promised price.
- If data is missing or weak, say so. Never invent a value.
- The AI may word advice, but it must not decide it.
- Never commit keys, `.env`, databases or personal data.

By contributing, you agree that your work is shared under the [AGPL-3.0](LICENSE).
