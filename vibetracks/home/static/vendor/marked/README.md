marked 18.1.1, vendored unchanged for the track README (readme.js; docs/peps/0006, "README").

- File: `marked.umd.js` from the npm tarball `marked-18.1.1.tgz`
  (sha256 c05b3cff890d35e1208805a01fd0501571d09a81e725de0559b10bdfae90adad), `lib/marked.umd.js`
  (sha256 b82b9334406d8bdd16b6236c08de1cb65b2a859873ca9503d9cc0b292ca3c12a). The UMD build: a classic script that
  sets `window.marked`. 47 KB.
- Licence: MIT (`LICENSE`).
- Loaded lazily by readme.js (a `<script>` appended the first time a track page has a README), always together with
  DOMPurify: marked's output is never put on the page unsanitised. No CDN: the home works offline.
