export default {
  tag: 'bb-transcripts', name: 'Session transcripts', version: 1, wave: 1,
  description: 'An attributed local chat archive with a stock session timeline and Markdown reader.',
  reads: [], settings: [{ id: 'session', type: 'text', label: 'Session ID', default: '' }], blocks: [],
  presets: [{ name: 'Session transcripts' }], empty: 'No transcript sources are registered for this track.',
};
