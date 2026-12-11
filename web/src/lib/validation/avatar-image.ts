export const AVATAR_BUCKET = "avatars";
export const AVATAR_MAX_BYTES = 5 * 1024 * 1024; // 5 MB
export const AVATAR_MIN_DIMENSION = 48;
export const AVATAR_MAX_DIMENSION = 8192;
export const AVATAR_MAX_PIXELS = 36_000_000;
export const AVATAR_SIGNED_URL_TTL_SECONDS = 900; // 15 minutes

export type AvatarMimeType = "image/jpeg" | "image/png" | "image/webp";
export type AvatarFileExtension = "jpg" | "png" | "webp";

export const ALLOWED_AVATAR_MIME_TYPES: ReadonlyArray<AvatarMimeType> = [
  "image/jpeg",
  "image/png",
  "image/webp",
];

export type AvatarInspectionResult =
  | {
      readonly valid: true;
      readonly mimeType: AvatarMimeType;
      readonly extension: AvatarFileExtension;
      readonly width: number;
      readonly height: number;
    }
  | {
      readonly valid: false;
      readonly error: string;
    };

function readUint16BE(bytes: Uint8Array, offset: number): number | null {
  const high = bytes[offset];
  const low = bytes[offset + 1];
  if (high === undefined || low === undefined) {
    return null;
  }
  return (high << 8) | low;
}

function readUint32BE(bytes: Uint8Array, offset: number): number | null {
  const b0 = bytes[offset];
  const b1 = bytes[offset + 1];
  const b2 = bytes[offset + 2];
  const b3 = bytes[offset + 3];
  if (
    b0 === undefined ||
    b1 === undefined ||
    b2 === undefined ||
    b3 === undefined
  ) {
    return null;
  }
  return ((b0 << 24) | (b1 << 16) | (b2 << 8) | b3) >>> 0;
}

function readUint32LE(bytes: Uint8Array, offset: number): number | null {
  const b0 = bytes[offset];
  const b1 = bytes[offset + 1];
  const b2 = bytes[offset + 2];
  const b3 = bytes[offset + 3];
  if (
    b0 === undefined ||
    b1 === undefined ||
    b2 === undefined ||
    b3 === undefined
  ) {
    return null;
  }
  return (b0 | (b1 << 8) | (b2 << 16) | (b3 << 24)) >>> 0;
}

function matchAscii(
  bytes: Uint8Array,
  offset: number,
  expected: string,
): boolean {
  if (offset + expected.length > bytes.length) {
    return false;
  }

  for (let i = 0; i < expected.length; i += 1) {
    if (bytes[offset + i] !== expected.charCodeAt(i)) {
      return false;
    }
  }
  return true;
}

function hasTextOrExecutablePrefix(bytes: Uint8Array): boolean {
  // Reject ELF executables, PE/DOS headers, shebang scripts, or leading XML/SVG markup.
  if (
    (bytes[0] === 0x4d && bytes[1] === 0x5a) || // MZ
    (bytes[0] === 0x23 && bytes[1] === 0x21) || // #!
    (bytes[0] === 0x7f &&
      bytes[1] === 0x45 &&
      bytes[2] === 0x4c &&
      bytes[3] === 0x46) // \x7fELF
  ) {
    return true;
  }

  const headSample = new TextDecoder("utf-8", { fatal: false })
    .decode(bytes.subarray(0, Math.min(bytes.length, 4096)))
    .trimStart()
    .toLowerCase();

  return (
    headSample.startsWith("<svg") ||
    headSample.startsWith("<?xml") ||
    headSample.startsWith("<!doctype") ||
    headSample.startsWith("<html") ||
    headSample.includes("<script") ||
    headSample.includes("<svg")
  );
}

function parsePngDimensions(
  bytes: Uint8Array,
): { readonly width: number; readonly height: number } | null {
  if (bytes.length < 24) {
    return null;
  }

  const signature = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a];
  for (let i = 0; i < signature.length; i += 1) {
    if (bytes[i] !== signature[i]) {
      return null;
    }
  }

  if (!matchAscii(bytes, 12, "IHDR")) {
    return null;
  }

  const width = readUint32BE(bytes, 16);
  const height = readUint32BE(bytes, 20);
  if (!width || !height) {
    return null;
  }

  return { width, height };
}

function isJpegSofMarker(marker: number): boolean {
  return (
    marker >= 0xc0 &&
    marker <= 0xcf &&
    marker !== 0xc4 &&
    marker !== 0xc8 &&
    marker !== 0xcc
  );
}

function parseJpegDimensions(
  bytes: Uint8Array,
): { readonly width: number; readonly height: number } | null {
  if (bytes.length < 4 || bytes[0] !== 0xff || bytes[1] !== 0xd8) {
    return null;
  }

  let offset = 2;
  while (offset + 3 < bytes.length) {
    if (bytes[offset] !== 0xff) {
      offset += 1;
      continue;
    }

    while (offset < bytes.length && bytes[offset] === 0xff) {
      offset += 1;
    }

    const marker = bytes[offset];
    if (marker === undefined) {
      break;
    }
    offset += 1;

    // Standalone markers without length field
    if (
      marker === 0x00 ||
      marker === 0x01 ||
      (marker >= 0xd0 && marker <= 0xd9)
    ) {
      if (marker === 0xd9) {
        break;
      }
      continue;
    }

    const segmentLength = readUint16BE(bytes, offset);
    if (!segmentLength || segmentLength < 2 || offset + segmentLength > bytes.length) {
      return null;
    }

    if (isJpegSofMarker(marker)) {
      if (segmentLength < 7) {
        return null;
      }
      const height = readUint16BE(bytes, offset + 3);
      const width = readUint16BE(bytes, offset + 5);
      if (!width || !height) {
        return null;
      }
      return { width, height };
    }

    offset += segmentLength;
  }

  return null;
}

function parseWebpDimensions(
  bytes: Uint8Array,
): { readonly width: number; readonly height: number } | null {
  if (
    bytes.length < 30 ||
    !matchAscii(bytes, 0, "RIFF") ||
    !matchAscii(bytes, 8, "WEBP")
  ) {
    return null;
  }

  // VP8X extended format
  if (matchAscii(bytes, 12, "VP8X")) {
    const b24 = bytes[24];
    const b25 = bytes[25];
    const b26 = bytes[26];
    const b27 = bytes[27];
    const b28 = bytes[28];
    const b29 = bytes[29];
    if (
      b24 === undefined ||
      b25 === undefined ||
      b26 === undefined ||
      b27 === undefined ||
      b28 === undefined ||
      b29 === undefined
    ) {
      return null;
    }
    const width = 1 + (b24 | (b25 << 8) | (b26 << 16));
    const height = 1 + (b27 | (b28 << 8) | (b29 << 16));
    return { width, height };
  }

  // VP8 lossless bitstream
  if (matchAscii(bytes, 12, "VP8L")) {
    const packed = readUint32LE(bytes, 21);
    if (packed === null) {
      return null;
    }
    const width = (packed & 0x3fff) + 1;
    const height = ((packed >> 14) & 0x3fff) + 1;
    return { width, height };
  }

  // VP8 lossy bitstream
  if (
    matchAscii(bytes, 12, "VP8 ") &&
    bytes[23] === 0x9d &&
    bytes[24] === 0x01 &&
    bytes[25] === 0x2a
  ) {
    const b26 = bytes[26];
    const b27 = bytes[27];
    const b28 = bytes[28];
    const b29 = bytes[29];
    if (
      b26 === undefined ||
      b27 === undefined ||
      b28 === undefined ||
      b29 === undefined
    ) {
      return null;
    }
    const width = (b26 | (b27 << 8)) & 0x3fff;
    const height = (b28 | (b29 << 8)) & 0x3fff;
    if (!width || !height) {
      return null;
    }
    return { width, height };
  }

  return null;
}

function validateImageDimensions(
  mimeType: AvatarMimeType,
  extension: AvatarFileExtension,
  dimensions: { readonly width: number; readonly height: number } | null,
): AvatarInspectionResult {
  if (!dimensions) {
    return {
      valid: false,
      error: "The uploaded image appears corrupted or incomplete.",
    };
  }

  const { width, height } = dimensions;
  if (width < AVATAR_MIN_DIMENSION || height < AVATAR_MIN_DIMENSION) {
    return {
      valid: false,
      error: `Avatar images must be at least ${AVATAR_MIN_DIMENSION} x ${AVATAR_MIN_DIMENSION} pixels.`,
    };
  }

  if (
    width > AVATAR_MAX_DIMENSION ||
    height > AVATAR_MAX_DIMENSION ||
    width * height > AVATAR_MAX_PIXELS
  ) {
    return {
      valid: false,
      error: `Avatar dimensions exceed the maximum allowed resolution (${AVATAR_MAX_DIMENSION}px).`,
    };
  }

  return {
    valid: true,
    mimeType,
    extension,
    width,
    height,
  };
}

/**
 * Performs strict server-side binary inspection of uploaded avatar bytes:
 * verifies magic bytes, rejects SVG/XML/executables, and validates JPEG/PNG/WebP image headers and dimensions.
 */
export function inspectAvatarImageBuffer(
  bytes: Uint8Array,
  declaredMimeType?: string,
): AvatarInspectionResult {
  if (declaredMimeType && declaredMimeType.toLowerCase().includes("svg")) {
    return {
      valid: false,
      error: "SVG images are not allowed. Upload a JPEG, PNG, or WebP image.",
    };
  }

  if (bytes.byteLength === 0) {
    return {
      valid: false,
      error: "Select an image file before uploading.",
    };
  }

  if (bytes.byteLength > AVATAR_MAX_BYTES) {
    return {
      valid: false,
      error: "Avatar images must be 5 MB or smaller.",
    };
  }

  if (hasTextOrExecutablePrefix(bytes)) {
    return {
      valid: false,
      error: "Unsupported or unsafe file contents. Upload a genuine JPEG, PNG, or WebP image.",
    };
  }

  const pngDimensions = parsePngDimensions(bytes);
  if (pngDimensions) {
    return validateImageDimensions("image/png", "png", pngDimensions);
  }

  const webpDimensions = parseWebpDimensions(bytes);
  if (webpDimensions) {
    return validateImageDimensions("image/webp", "webp", webpDimensions);
  }

  if (bytes[0] === 0xff && bytes[1] === 0xd8 && bytes[2] === 0xff) {
    const jpegDimensions = parseJpegDimensions(bytes);
    return validateImageDimensions("image/jpeg", "jpg", jpegDimensions);
  }

  return {
    valid: false,
    error: "Unsupported image format. Please choose a valid JPEG, PNG, or WebP photo.",
  };
}
