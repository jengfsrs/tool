// Render LaTeX to self-contained SVG for the transcript pop-up (no runtime CDN needed).
// Needs mathjax-full@3.2.2: `npm install mathjax-full@3.2.2` in any scratch folder, then
//   NODE_PATH=<that folder>/node_modules node tex2svg.cjs < in.json > out.json
// in.json: ["tex", ...] (display math); out.json: ["<svg ...>", ...]
const { mathjax } = require('mathjax-full/js/mathjax.js');
const { TeX } = require('mathjax-full/js/input/tex.js');
const { SVG } = require('mathjax-full/js/output/svg.js');
const { liteAdaptor } = require('mathjax-full/js/adaptors/liteAdaptor.js');
const { RegisterHTMLHandler } = require('mathjax-full/js/handlers/html.js');
const { AllPackages } = require('mathjax-full/js/input/tex/AllPackages.js');
const adaptor = liteAdaptor(); RegisterHTMLHandler(adaptor);
const doc = mathjax.document('', { InputJax: new TeX({ packages: AllPackages }), OutputJax: new SVG({ fontCache: 'none' }) });
const input = JSON.parse(require('fs').readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(input.map(t => {
  const node = doc.convert(t, { display: true });
  return adaptor.innerHTML(node);
})));
