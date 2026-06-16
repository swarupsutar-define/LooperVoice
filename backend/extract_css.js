const fs = require('fs');
const content = fs.readFileSync('d:/project/LooperVoice/server/LooperVoice Ops Dashboard.html', 'utf8');
const cssStart = 1629424;
const cssEnd = 1682400;
const raw = content.slice(cssStart, cssEnd);

// Verify char codes at position 0 and around first newline
const bsIdx = raw.indexOf(String.fromCharCode(92));  // backslash
console.log('First backslash at:', bsIdx);
console.log('Char at bsIdx:', raw.charCodeAt(bsIdx), 'next:', raw.charCodeAt(bsIdx+1));

// Also check for actual newline char 10
const nlIdx = raw.indexOf(String.fromCharCode(10));
console.log('First real newline at:', nlIdx);

// Build replacement
let css = '';
for (let i = 0; i < raw.length; i++) {
  const c = raw.charCodeAt(i);
  if (c === 92 && i + 1 < raw.length) {
    const next = raw.charCodeAt(i + 1);
    if (next === 110) { css += '\n'; i++; continue; }  // \n
    if (next === 116) { css += '\t'; i++; continue; }  // \t
    if (next === 114) { css += '\r'; i++; continue; }  // \r
  }
  css += raw[i];
}

console.log('After replacement, first 400 chars:');
console.log(css.slice(0, 400));
console.log('Length:', css.length);
fs.writeFileSync('d:/project/LooperVoice/server/frontend/_ref.css', css);
console.log('Written!');
