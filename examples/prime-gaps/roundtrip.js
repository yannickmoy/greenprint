// stdin: JSON array of {tex, display}; stdout: JSON array of {text} or {error}
const katex = require('katex');
let buf = '';
process.stdin.on('data', d => buf += d);
process.stdin.on('end', () => {
  const items = JSON.parse(buf);
  const out = items.map(({tex, display}) => {
    try {
      const html = katex.renderToString(tex, {displayMode: display, output: 'html', throwOnError: true, strict: 'ignore', trust: false});
      return {html};
    } catch (e) { return {error: String(e.message || e)}; }
  });
  process.stdout.write(JSON.stringify(out));
});
