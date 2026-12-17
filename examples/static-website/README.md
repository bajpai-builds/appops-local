# Reference Integration: Static Website (Mode 1 URL-Only)

Serve this static directory locally without modifying source code:

```powershell
py -3.12 -m http.server 8092 --bind 127.0.0.1 --directory examples\static-website
```

Then register and monitor it via URL-only mode:

```powershell
.\appops.ps1 add --name static-site --type website --mode url --scope local `
  --url http://127.0.0.1:8092 --health-path /index.html --keyword HEALTHY
```
