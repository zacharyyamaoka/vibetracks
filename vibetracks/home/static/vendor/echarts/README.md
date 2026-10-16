Apache ECharts 6.1.0, vendored unchanged for the KPI progress chart (kpi-chart.js; docs/peps/0005).

- File: `echarts.common.min.js` from the npm tarball `echarts-6.1.0.tgz`
  (sha256 681aff88cc1038c3fa941a3a53d1b177a52250b05335efc607d6105ae13be481), `dist/echarts.common.min.js`
  (sha256 61f13280aba3161f77fc801bf5f9c786f55f10432153a0683fc5cc0700b013d5). The "common" build: line, bar,
  pie, scatter, grid, graphic, toolbox, tooltip, axisPointer, markLine / markPoint / markArea, legend, dataZoom,
  aria, dataset; canvas and SVG renderers. 715 KB (240 KB gzipped), against 1.12 MB for the full build.
- Licence: Apache-2.0 (`LICENSE`, `NOTICE`); it bundles code under the d3 licence (`LICENSE-d3`).
- Loaded lazily by kpi-chart.js (a `<script>` appended on first use), so a page without a KPI chart never fetches it.
  No CDN: the home works offline.
