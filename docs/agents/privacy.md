# Privacy and secrets

Read the [shared governance and role read map](../../AGENTS.md) first. Section numbers retain their original governance meaning.

## 14. Privacy and secrets

CI scans the repository for common PII and secrets:

```bash
python tools/privacy_scan.py
```

Never commit:

- passwords;
- API keys;
- access tokens;
- client secrets;
- database credentials;
- SMTP credentials;
- private certificates;
- production configuration secrets;
- local `.env` files;
- local Excel workbooks containing business data.

Do not print secret values in diagnostics.

Use `.env.example` and the existing environment-variable/configuration mechanisms for examples.
