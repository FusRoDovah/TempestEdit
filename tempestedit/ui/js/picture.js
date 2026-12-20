// Small calculations about pictures, without any elements of the page.

/** Where an image is cut. The same calculation as ImageSplit in operations/image_join.py. */
export function tiles(options, width, height) {
  const cuts = (side, parts, length) => {
    if (options.mode === 'parts') {
      const count = Math.min(side, Math.max(1, parts));
      return Array.from({ length: count + 1 }, (_, index) => Math.round((side * index) / count));
    }
    const step = Math.max(1, length);
    return [...Array.from({ length: Math.ceil(side / step) }, (_, index) => index * step), side];
  };
  const across = cuts(width, options.columns, options.width);
  const down = cuts(height, options.rows, options.height);
  return { across, down, count: (across.length - 1) * (down.length - 1) };
}

/** Red, green and blue (0 to 255) as a CSS colour with hue, saturation and lightness. */
export function hsl(red, green, blue) {
  const [r, g, b] = [red, green, blue].map((value) => value / 255);
  const most = Math.max(r, g, b);
  const least = Math.min(r, g, b);
  const range = most - least;
  const light = (most + least) / 2;
  const strength = range ? range / (1 - Math.abs(2 * light - 1)) : 0;
  const turn = !range ? 0 : most === r ? ((g - b) / range + 6) % 6 : most === g ? (b - r) / range + 2 : (r - g) / range + 4;
  return `hsl(${Math.round(turn * 60) % 360}, ${Math.round(strength * 100)}%, ${Math.round(light * 100)}%)`;
}

const near = (value) => Math.min(1.2, Math.max(-0.2, value));
const short = (value) => Math.round(value * 10_000) / 10_000;

/** Add a place to a stroke, unless it is almost where the last one was. */
export function follow(stroke, x, y, least = 0.003) {
  const [lastX, lastY] = stroke.slice(-2);
  if (stroke.length > 1 && Math.hypot(x - lastX, y - lastY) < least) return false;
  stroke.push(short(near(x)), short(near(y)));
  return true;
}
