# Private Staging Snapshot

The snapshot is copied from an allowlist, not cloned or exported with the
original Git history. Public example videos and the browser demo bundle are
included; local exports, project data, raw personal imports, databases,
dotenv files, dependency caches and test results are excluded.
Blank/sample configuration is shipped as documentation-only
`settings.variables.example` and `deploy/railway/*.variables.example`.
When older local guides refer to a corresponding `.env.example`, use the
renamed sample to configure your local environment. Never commit the result.

Run `deploy/create-staging-snapshot.ps1 -Destination <new-directory>` from
the original checkout to recreate the copy. Always scan the resulting
directory and review staged paths before uploading. Keep build and test
outputs outside the snapshot.

Create a new **private, empty** GitHub repository named `plotize-staging`
without a README, license or .gitignore. From the sanitized directory only:

```powershell
git init -b staging
git add --all
git diff --cached --stat
git diff --cached --check
git commit -m "Initial sanitized Plotize staging release"
git remote add origin https://github.com/YOUR-OWNER/plotize-staging.git
git push -u origin staging
```

Do not run these commands from the original checkout. Keep rendering
disabled until the target worker passes the isolation and scratch-limit
checks in the [Railway runbook](deployment-railway.md).
