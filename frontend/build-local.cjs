// Local alternative build for the manual validation dashboard.
// Outputs are kept outside the tracked source and the existing Vite dist.
const esbuild = require('esbuild');
const fs = require('fs');
const path = require('path');
const output = path.resolve(__dirname, '../runs/road-demo-dashboard/site');
fs.mkdirSync(output, {recursive: true});
if (fs.existsSync(path.join(__dirname, 'public'))) fs.cpSync(path.join(__dirname, 'public'), output, {recursive: true});
esbuild.build({
  entryPoints: [path.join(__dirname, 'src/main.tsx')], bundle: true,
  outfile: path.join(output, 'assets/app.js'), format: 'esm', minify: true,
  loader: {'.png': 'file', '.svg': 'file'}, assetNames: 'assets/[name]-[hash]',
  define: {'import.meta.env': JSON.stringify({VITE_API_BASE:'http://127.0.0.1:8002', VITE_DEMO_TWIN:''}), 'process.env.NODE_ENV':'"production"'},
}).then(() => {
  const html = fs.readFileSync(path.join(__dirname, 'index.html'), 'utf8')
    .replace(/<script type="module"[^>]*><\/script>/, '<link rel="stylesheet" href="/assets/app.css"><script type="module" src="/assets/app.js"></script>');
  fs.writeFileSync(path.join(output, 'index.html'), html);
  console.log(output);
}).catch(error => { console.error(error); process.exitCode = 1; });
