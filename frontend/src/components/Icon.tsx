const paths = {
  back: "M20 12H4m7-7-7 7 7 7",
  network: "M10 3h4v5h-4zM3 16h5v5H3zM16 16h5v5h-5zM12 8v4m-6.5 4v-4h13v4",
  spark: "m10 3 1.8 5.8L18 11l-6.2 2.2L10 20l-2.2-6.8L2 11l5.8-2.2L10 3M19 2v5m-2.5-2.5h5M19 15v5m-2.5-2.5h5",
  pause: "M8 5v14m8-14v14",
  play: "M6 4v16l13-8z",
  download: "M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4",
  checkmark: "m5 12 4 4 10-10",
  graph: "M15 5a3 3 0 1 1-6 0 3 3 0 0 1 6 0M8 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0m14 0a3 3 0 1 1-6 0 3 3 0 0 1 6 0M8 18h8M6.5 15.3l4-7.6m3 0 4 7.6",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0m-2 5 6 6",
  expand: "M9 4H4v5m11-5h5v5M4 15v5h5m6 0h5v-5",
  collapse: "M4 9h5V4m6 0v5h5M4 15h5v5m6 0v-5h5",
  center: "M12 2v5m0 10v5M2 12h5m10 0h5M19.5 12a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0",
  plus: "M12 5v14M5 12h14",
  minus: "M5 12h14",
  user: "M20 21v-1.6a6 6 0 0 0-6-6h-4a6 6 0 0 0-6 6V21M16 6.5a4 4 0 1 1-8 0 4 4 0 0 1 8 0",
  lock: "M6 10h12a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2M7.5 10V7a4.5 4.5 0 0 1 9 0v3M12 14.5v2.5",
  eye: "M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0",
  hidden: "M3 3l18 18M10 5c8-1 12 7 12 7s-.8 1.7-2.5 3.4M5.5 7.5C3 9.4 2 12 2 12s3.5 7 10 7a11 11 0 0 0 4.4-.9M10 10a3 3 0 0 0 4 4",
  arrow: "M4 12h15m-6-6 6 6-6 6",
  up: "M12 20V4m-7 7 7-7 7 7",
  down: "m6 9 6 6 6-6",
  moon: "M20.8 14.8a9.2 9.2 0 0 1-11.6-11.6A9.2 9.2 0 1 0 20.8 14.8Z",
  sun: "M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0M12 2v2m0 16v2M2 12h2m16 0h2M4.93 4.93l1.42 1.42m11.3 11.3 1.42 1.42m0-14.14-1.42 1.42M6.35 17.65l-1.42 1.42",
  exit: "M10 4H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h5m6-13 5 5-5 5m5-5H9",
  library: "M3 4h4v16H3zM10 4h3v16h-3zM16 5l3-1 3 15-3 1z",
  message: "M21 12a9 9 0 0 1-9 9c-1.5 0-3-.4-4.2-1L3 21l1-4.8A9 9 0 1 1 21 12ZM8 10h8m-8 4h5",
  file: "M13 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V10ZM13 3v7h7M8 13h8M8 17h6",
  trash: "M3 6h18M9 6V3h6v3M5 6l1 13a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2l1-13M10 10v7m4-7v7",
  sliders: "M3 7h10m4 0h4M3 17h4m4 0h10M13 4.5v5m-2 5v5",
  layers: "m2 8 10-5 10 5-10 5zM2 12l10 5 10-5M2 16l10 5 10-5",
  close: "M6 6l12 12M18 6 6 18",
  book: "M12 6C9 4 6 4 2 5v14c4-1 7-1 10 1 3-2 6-2 10-1V5c-4-1-7-1-10 1v14",
  upload: "M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3M12 4v11M7 9l5-5 5 5",
  quote: "M5 14a4 4 0 1 1 4-4c0 5-2 8-5 10m12-6a4 4 0 1 1 4-4c0 5-2 8-5 10",
  check: "m4 12 5 5 11-11",
};

export default function Icon({ name, size = 18 }: { name: keyof typeof paths; size?: number }) {
  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" stroke="currentColor"
    strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" fill="none">
    <path d={paths[name]} />
  </svg>;
}
