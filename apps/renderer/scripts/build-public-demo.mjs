import {build} from 'esbuild';

await build({
  entryPoints: ['src/public-demo.tsx'],
  outfile: '../web/public/demo/player.js',
  bundle: true,
  minify: true,
  legalComments: 'eof',
  jsx: 'automatic',
  platform: 'browser',
  target: ['es2022'],
  define: {'process.env.NODE_ENV': '"production"'},
});
