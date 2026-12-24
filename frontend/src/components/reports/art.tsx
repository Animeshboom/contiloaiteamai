/** Original artwork for the report pages, drawn here so nothing is fetched or borrowed. */

/** Dusk over temple spires: the banner's backdrop when a project has no picture of its own. */
export function SkylineArt() {
  return (
    <svg aria-hidden className="absolute inset-0 size-full" viewBox="0 0 800 120" preserveAspectRatio="xMidYMax slice">
      <defs>
        <linearGradient id="st-sky" x1="0" x2="1">
          <stop offset="0" stopColor="#2a0710" /><stop offset=".35" stopColor="#7a1a22" /><stop offset=".55" stopColor="#d9692b" />
          <stop offset=".72" stopColor="#8d2426" /><stop offset="1" stopColor="#2a0710" />
        </linearGradient>
        <radialGradient id="st-sun"><stop offset="0" stopColor="#ffd98a" /><stop offset=".4" stopColor="#f4a44a" stopOpacity=".7" /><stop offset="1" stopColor="#f4a44a" stopOpacity="0" /></radialGradient>
      </defs>
      <rect width="800" height="120" fill="url(#st-sky)" />
      <circle cx="450" cy="78" r="70" fill="url(#st-sun)" />
      <path fill="#7d2a22" opacity=".65" d="M0 120V92l60-14 50 12 70-22 60 20 90-10 80 14 100-24 90 22 80-16 120 18v28z" />
      <g fill="#3a0c12">
        <path d="M330 120V88h6V70h5l3-14h4l3-12 2-8 2 8 3 12h4l3 14h5v18h6v32z" />
        <path d="M376 120V76h7V54h6l4-16h5l3-14 3-12 3 12 3 14h5l4 16h6v22h7v44z" />
        <path d="M434 120V92h5V78h5l3-12h3l2-11 2 11h3l3 12h5v14h5v28z" />
        <path d="M300 120v-20h10l8-10 8 10h8v20zm170 0V99h9l9-11 9 11h10v21z" />
      </g>
      <g fill="#ffd98a" opacity=".8"><rect x="388" y="92" width="4" height="9" rx="2" /><rect x="401" y="92" width="4" height="9" rx="2" /><rect x="349" y="100" width="3" height="7" rx="1.5" /><rect x="450" y="102" width="3" height="7" rx="1.5" /></g>
      <path fill="#22060c" d="M0 120v-12l90-6 80 8 110-7 60 9 120-4 110 6 130-10 100 9v7z" />
    </svg>
  )
}

/** An artist at the desk beside a studio camera, for the foot of the sidebar. */
export function StudioArt() {
  return (
    <svg aria-hidden viewBox="0 0 200 150" className="w-full" preserveAspectRatio="xMidYMax meet">
      <defs><radialGradient id="st-glow"><stop offset="0" stopColor="#ff6a5a" stopOpacity=".75" /><stop offset="1" stopColor="#ff6a5a" stopOpacity="0" /></radialGradient></defs>
      <ellipse cx="128" cy="92" rx="78" ry="62" fill="url(#st-glow)" />
      <g fill="#12040a">
        <circle cx="38" cy="52" r="13" /><circle cx="64" cy="54" r="10" />
        <path d="M26 66h48v24H26z" /><path d="M74 72l18-8v24l-18-8z" />
        <path d="M46 90h8l1 8 18 50h-6L51 104v44h-5v-44l-16 44h-6l20-50z" />
        <path d="M118 76h52a4 4 0 0 1 4 4v36h-60V80a4 4 0 0 1 4-4zM138 116h12v10h-12z" />
        <path d="M100 126h96v6h-96zM108 132h5v18h-5zm76 0h5v18h-5z" />
        <circle cx="100" cy="86" r="11" /><path d="M84 126c0-18 6-28 17-28 9 0 15 7 18 16l12 8-3 5-17-7v30H84z" />
      </g>
      <rect x="119" y="81" width="50" height="30" rx="2" fill="#ff8d6b" opacity=".85" />
      <path d="M126 104l12-14 8 9 6-6 11 11z" fill="#5a0f1c" />
    </svg>
  )
}
