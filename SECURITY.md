# Security Policy

同频 Campus handles personal data about students, so we take security reports seriously.

## Reporting a vulnerability

**Please do not report security vulnerabilities in public GitHub issues, discussions or pull requests.**

Report privately through GitHub instead:

1. Open the repository's **Security** tab.
2. Click **Report a vulnerability** (GitHub private vulnerability reporting).
3. Describe the issue, how to reproduce it, the affected version or commit, and the possible impact.

Only the maintainers can see your report.

Please:

- Give us reasonable time to fix the issue before disclosing it publicly. We aim for **90 days** or less.
- Test only against your **own local or self-hosted instance**, never against other people's deployments or the official hosted service.
- Don't access, change or keep anyone else's data. If you come across personal data by accident, stop, don't share it, and tell us.

## What to expect

- We acknowledge your report within **5 working days**.
- We give you an assessment and a planned fix timeline within **14 days**.
- We credit you in the release notes when the fix ships, unless you'd rather stay anonymous.

## Scope

In scope: the code in this repository (the Django backend, the student service layer, the frontend and the example deployment scripts).

Out of scope: vulnerabilities that only exist in someone else's self-hosted configuration, social-engineering attacks, denial-of-service testing, and problems in third-party dependencies that are already publicly known (please report those upstream).

## Supported versions

Only the latest commit on `main` receives security fixes while the project is pre-1.0.
