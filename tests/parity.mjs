// Read a single JSON batch to avoid starting Node once per sample.
import fs from 'node:fs';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const Engine = require('../src/engine.js');
const engine = Engine.create(require('../data/words.json'), require('../data/platforms.json'), {
  industries: require('../data/industries.json'), opencc: require('../vendor/opencc-js/t2cn.js')
});
const output = JSON.parse(fs.readFileSync(0, 'utf8')).map(row => {
  const {text, normalize = true, industry} = row;
  const platforms = row.platforms.includes('all') ? [] : row.platforms;
  const opts = {normalize, industry, platforms};
  function snapshot(matches) {
    const hits = matches.map(m => [m.rule.id, m.rule.level, m.text, m.matchedText,
      Array.from(text.slice(0, m.start)).length, Array.from(text.slice(0, m.end)).length,
      m.confidence, m.reviewRequired]);
    return [hits, engine.buildRewrite(text, matches).text];
  }
  return [snapshot(engine.findMatches(text, opts)), snapshot(engine.findPlatformMatches(text, opts))];
});
process.stdout.write(JSON.stringify(output));
