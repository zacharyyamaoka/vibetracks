// Report kit: inlined into every page report_templates/build.py writes. No dependencies, no network except the
// "is it up?" probe of each run[].url the report's own header names.
(function () {
  'use strict'
  var $$ = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)) }

  function copyText(text, button) {
    var done = function () {
      var was = button.textContent
      button.textContent = 'Copied'; button.classList.add('done')
      setTimeout(function () { button.textContent = was; button.classList.remove('done') }, 1200)
    }
    var fallback = function () {
      var area = document.createElement('textarea')
      area.value = text; document.body.appendChild(area); area.select()
      try { document.execCommand('copy') } catch (e) {}
      document.body.removeChild(area); done()
    }
    try { navigator.clipboard.writeText(text).then(done, fallback) } catch (e) { fallback() }
  }

  // Copy buttons on run-command fences (and anything else carrying data-copy).
  $$('button.copy[data-copy]').forEach(function (button) {
    button.addEventListener('click', function () { copyText(button.getAttribute('data-copy'), button) })
  })

  // "Is it up?": a no-cors fetch either resolves (something answered on that port) or fails. Text says it, not
  // only the dot's colour.
  function probe(el) {
    var url = el.getAttribute('data-url')
    var ctl = 'AbortController' in window ? new AbortController() : null
    var timer = setTimeout(function () { if (ctl) ctl.abort() }, 2500)
    var set = function (state) {
      clearTimeout(timer)
      el.setAttribute('data-state', state)
      el.textContent = state === 'up' ? 'up' : 'not running'
      el.title = state === 'up' ? url + ' answered' : url + ' did not answer; run the command below'
    }
    try {
      fetch(url, { mode: 'no-cors', cache: 'no-store', signal: ctl ? ctl.signal : undefined }).then(
        function () { set('up') }, function () { set('down') })
    } catch (e) { set('down') }
  }
  var probes = $$('.probe[data-url]')
  probes.forEach(probe)
  if (probes.length) {
    setInterval(function () { if (!document.hidden) probes.forEach(probe) }, 15000)
  }

  // Ledger: tiles and chips filter the rows; the vote exports as Markdown.
  $$('.ledger-block').forEach(function (block) {
    var rows = $$('tbody tr', block)
    var buttons = $$('[data-filter]')  // the filter chips above the rows and the summary tiles under the verdict
    function apply(filter) {
      rows.forEach(function (row) {
        var show = filter === 'all' || row.getAttribute('data-state') === filter ||
          (filter === 'needs' && row.getAttribute('data-needs') === '1')
        row.style.display = show ? '' : 'none'
      })
      buttons.forEach(function (b) { b.setAttribute('aria-pressed', b.getAttribute('data-filter') === filter ? 'true' : 'false') })
    }
    buttons.forEach(function (b) {
      b.addEventListener('click', function () {
        apply(b.getAttribute('aria-pressed') === 'true' && b.getAttribute('data-filter') !== 'all' ? 'all' : b.getAttribute('data-filter'))
        if (b.classList.contains('tile')) block.scrollIntoView({ behavior: 'smooth', block: 'start' })
      })
    })

    var exportButton = block.parentNode.querySelector('button.export-votes')
    var count = block.parentNode.querySelector('.vote-count')
    function votes() {
      return rows.map(function (row) {
        var picked = row.querySelector('input[type=radio]:checked')
        return picked ? { id: row.getAttribute('data-id'), title: row.getAttribute('data-title'), vote: picked.value } : null
      }).filter(Boolean)
    }
    block.addEventListener('change', function () { if (count) count.textContent = votes().length + ' of ' + rows.length + ' voted' })
    if (exportButton) {
      exportButton.addEventListener('click', function () {
        var picked = votes()
        var lines = ['## Decisions: ' + document.title, '']
        if (!picked.length) lines.push('_No votes yet._')
        picked.forEach(function (v) { lines.push('- **' + v.vote + '** · ' + v.id + ' · ' + v.title) })
        copyText(lines.join('\n') + '\n', exportButton)
      })
    }
  })
})()
