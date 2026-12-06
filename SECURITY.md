# Security Policy

## Supported versions

AIOS is under active pre-1.0 development. Security fixes are applied to the
`main` branch only.

## Reporting a vulnerability

Please **do not** open a public issue for security vulnerabilities.

Instead, report privately via GitHub's
[private vulnerability reporting](https://github.com/varunpant17/AIOS/security/advisories/new)
(Security → Report a vulnerability), or contact the maintainer directly.

Include:

- A description of the vulnerability and its impact
- Steps to reproduce (proof-of-concept if possible)
- Affected components or endpoints

You can expect an acknowledgement within a few business days. Please allow
reasonable time for a fix before any public disclosure.

## Handling secrets

- Never commit `.env` files or credentials. `.env` is gitignored and secret
  scanning (gitleaks) runs in CI.
- Production secrets must be injected at runtime via a secret manager, never
  baked into images or committed to the repository.
- The application never logs secret values; settings representations omit the
  database URL and API keys.
