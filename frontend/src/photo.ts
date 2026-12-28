const MAX_SIDE = 2560;
const MAX_BYTES = 5 * 1024 * 1024;

function encode(canvas: HTMLCanvasElement, quality: number) {
  return new Promise<Blob>((resolve, reject) =>
    canvas.toBlob(
      (blob) => (blob?.type === "image/jpeg" ? resolve(blob) : reject(new Error("JPEG encoding failed"))),
      "image/jpeg",
      quality,
    ),
  );
}

// The browser applies EXIF orientation to natural dimensions and drawImage.
// Only decoded pixels reach the new JPEG. The original URL stays on this device.
export async function preparePhoto(file: File, url: string, signal: AbortSignal): Promise<Blob> {
  if (!file.size || !/^image\/(jpeg|png|webp|heic|heif|avif)$/i.test(file.type)) {
    throw new Error("Unsupported photo");
  }
  const image = new Image();
  image.src = url;
  await image.decode();
  signal.throwIfAborted();
  const scale = Math.min(1, MAX_SIDE / Math.max(image.naturalWidth, image.naturalHeight));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
  canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
  try {
    const context = canvas.getContext("2d", { alpha: false });
    if (!context) throw new Error("Canvas unavailable");
    context.fillStyle = "white";
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.imageSmoothingQuality = "high";
    context.drawImage(image, 0, 0, canvas.width, canvas.height);
    for (const quality of [0.91, 0.78, 0.6]) {
      signal.throwIfAborted();
      const photo = await encode(canvas, quality);
      if (photo.size <= MAX_BYTES) return photo;
    }
    throw new Error("Image too large");
  } finally {
    canvas.width = canvas.height = 0;
  }
}
