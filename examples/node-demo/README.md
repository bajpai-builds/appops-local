# Reference Integration: Node.js Sample

Start locally (requires Node.js):

```powershell
cd examples\node-demo
node server.js
```

Register with AppOps Local:

```powershell
.\appops.ps1 add --name node-demo --type nodejs --mode local --scope local `
  --url http://127.0.0.1:8091 --health-path /health --keyword ok
```
