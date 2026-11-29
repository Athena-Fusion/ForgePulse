export function plantTime(timestamp: string, offset: string) {
  const minutes =
    (Number(offset.slice(1, 3)) * 60 + Number(offset.slice(4))) *
    (offset.startsWith("-") ? -1 : 1);
  // Preserve the source's submillisecond ordering and display precision.
  const local = new Date(Date.parse(timestamp) + minutes * 60_000)
    .toISOString()
    .slice(0, 19)
    .replace("T", " ");
  const fraction = timestamp.match(/\.([0-9]+)/)?.[1];
  return local + (fraction ? "." + fraction : "");
}
