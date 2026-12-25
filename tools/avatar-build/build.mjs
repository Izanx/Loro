// Writes the faces of «Bots» (loro-faces.mjs): SVG for the web, WebP for Android. Run again only when they change.
import { mkdirSync, writeFileSync } from 'node:fs';
import sharp from 'sharp';
import { FACES, svg } from './loro-faces.mjs';

const web = new URL('../../server/loro_api/web/static/avatars/', import.meta.url);
const android = new URL('../../app/src/main/res/drawable-nodpi/', import.meta.url);
mkdirSync(web, { recursive: true });
mkdirSync(android, { recursive: true });
for (const id of Object.keys(FACES)) {
  writeFileSync(new URL(`${id}.svg`, web), `${svg(id)}\n`);
  await sharp(Buffer.from(svg(id))).resize(256, 256).webp({ quality: 90 }).toFile(new URL(`bot_${id}.webp`, android).pathname);
}
console.log(`${Object.keys(FACES).length} faces written`);
