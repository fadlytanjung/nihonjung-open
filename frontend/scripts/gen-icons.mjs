// Generates PWA/install icons from static/logo.svg. Run: node scripts/gen-icons.mjs
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";

import sharp from "sharp";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const svg = readFileSync(resolve(root, "static/logo.svg"));
const BG = "#18233F"; // brand dark — fills the square behind the round mark
const out = (name) => resolve(root, "static", name);

async function transparent(size, name) {
  await sharp(svg, { density: 384 })
    .resize(size, size, { fit: "contain", background: { r: 0, g: 0, b: 0, alpha: 0 } })
    .png()
    .toFile(out(name));
}

async function onBackground(size, name, scale) {
  const inner = Math.round(size * scale);
  const mark = await sharp(svg, { density: 384 })
    .resize(inner, inner, { fit: "contain", background: { r: 0, g: 0, b: 0, alpha: 0 } })
    .png()
    .toBuffer();
  await sharp({ create: { width: size, height: size, channels: 4, background: BG } })
    .composite([{ input: mark, gravity: "center" }])
    .png()
    .toFile(out(name));
}

await transparent(192, "icon-192.png");
await transparent(512, "icon-512.png");
await onBackground(512, "icon-maskable-512.png", 0.72); // maskable safe zone (~80%)
await onBackground(180, "apple-touch-icon.png", 0.92); // iOS home-screen (square, rounded by OS)
console.log("✓ icons generated in static/");
