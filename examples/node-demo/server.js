// Minimal zero-dependency Node.js sample server bound strictly to 127.0.0.1
'use strict';

const http = require('http');

const PORT = Number(process.env.PORT || 8091);
let healthy = true;

const server = http.createServer((req, res) => {
  if (req.url === '/health') {
    const code = healthy ? 200 : 503;
    res.writeHead(code, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ status: healthy ? 'ok' : 'degraded', service: 'node-demo' }));
    return;
  }
  res.writeHead(200, { 'Content-Type': 'application/json' });
  res.end(JSON.stringify({ message: 'AppOps Node.js reference demo', healthy }));
});

server.listen(PORT, '127.0.0.1', () => {
  console.log(`node-demo listening on http://127.0.0.1:${PORT}`);
});
