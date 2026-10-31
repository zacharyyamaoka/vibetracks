// Review layer: image zoom and inline comments on any report, plus "Copy feedback for AI". review_layer.py inlines
// it after the vendored viewerjs (in scope as `Viewer`) and dom-anchor-text-quote (as `TextQuoteAnchor`), all inside
// one function, so nothing here becomes a page global. Its UI lives in a shadow root, so the report's CSS and
// text never mix with it and the report's own markup is never changed. No network.
(function () {
  'use strict'
  if (window.__reportReviewLayer) return
  window.__reportReviewLayer = { version: 1 }

  var NS = 'report-review'
  var KEY = NS + ':' + location.pathname       // comments, per page
  var PANEL_KEY = NS + ':panel'                // panel width and fold, across reports
  var MIN_W = 260, MAX_W = 900
  var $ = function (sel, root) { return (root || shadow).querySelector(sel) }
  var esc = function (s) { return String(s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c] }) }

  // WHY every storage call is wrapped: file:// pages, private windows and blocked site data can throw; the page
  // must still work, the comments then live only as long as the tab.
  var storageOk = true
  function load(key, fallback) {
    try { var raw = localStorage.getItem(key); return raw ? JSON.parse(raw) : fallback } catch (e) { storageOk = false; return fallback }
  }
  function store(key, value) {
    try { localStorage.setItem(key, JSON.stringify(value)) } catch (e) { storageOk = false; renderHint() }
  }

  var state = load(KEY, null) || {}
  state = { v: 1, comments: Array.isArray(state.comments) ? state.comments : [], overall: state.overall || '' }
  var panelState = load(PANEL_KEY, null) || {}
  panelState = { width: clampWidth(panelState.width || 360), open: panelState.open === true }
  function save() { store(KEY, state) }
  function savePanel() { store(PANEL_KEY, panelState) }
  function clampWidth(w) { return Math.max(MIN_W, Math.min(MAX_W, Math.round(Number(w) || 360), Math.max(MIN_W, window.innerWidth - 120))) }

  // The text the comments anchor to: the report's <main>, else its <body>. The layer's own UI is in a shadow root
  // and so is not part of this text.
  function root() { return document.querySelector('main') || document.body }

  // ------------------------------------------------------------ the host and its shadow root
  var host = document.createElement('report-review-layer')
  host.setAttribute('data-version', '1')
  var shadow = host.attachShadow({ mode: 'open' })
  shadow.innerHTML = '<style>' + REVIEW_CSS + '</style>' +
    '<div class="overlay" part="overlay"></div>' +
    '<div class="chip" data-testid="rv-select-chip"><button class="primary" type="button">Comment</button></div>' +
    '<div class="chip media" data-testid="rv-media-chip"><button type="button" data-act="zoom">Zoom</button><button class="primary" type="button" data-act="comment">Comment</button></div>' +
    '<div class="composer" role="dialog" aria-label="Comment" data-testid="rv-composer"><div class="what"></div>' +
    '<textarea placeholder="Your comment for the agent…" aria-label="Comment"></textarea>' +
    '<div class="actions"><small>Ctrl+Enter saves · Esc cancels</small><button type="button" data-act="cancel">Cancel</button>' +
    '<button class="primary" type="button" data-act="save">Save</button></div></div>' +
    '<aside class="panel" data-testid="rv-panel" aria-label="Review comments" hidden><div class="resizer" data-testid="rv-resizer" title="Drag to resize"></div>' +
    '<div class="head"><b>Review<span class="count"></span></b><button class="primary" type="button" data-act="copy" data-testid="rv-copy">Copy feedback for AI</button>' +
    '<button class="quiet" type="button" data-act="fold" title="Fold the panel" aria-label="Fold the panel">Fold ›</button></div>' +
    '<div class="body"><p class="hint"></p><label class="overall" for="rv-overall">Overall note</label>' +
    '<textarea id="rv-overall" data-testid="rv-overall" placeholder="Anything about the report as a whole…"></textarea>' +
    '<div class="list" data-testid="rv-list"></div></div></aside>' +
    '<button class="tab" type="button" data-testid="rv-tab" hidden>Comments</button>' +
    '<div class="lightbox"></div><div class="toast" role="status" aria-live="polite"></div>'
  ;(document.body || document.documentElement).appendChild(host)

  var overlay = $('.overlay'), selectChip = $('[data-testid=rv-select-chip]'), mediaChip = $('[data-testid=rv-media-chip]')
  var composer = $('.composer'), panel = $('.panel'), tab = $('.tab'), list = $('.list'), overallBox = $('#rv-overall')
  var lightboxHost = $('.lightbox'), toast = $('.toast')
  var ours = function (event) { return event.composedPath && event.composedPath().indexOf(host) !== -1 }

  // Light / dark: the report's data-theme wins, else the OS.
  var darkQuery = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null
  function syncTheme() {
    var theme = document.documentElement.getAttribute('data-theme')
    var dark = theme === 'dark' || (theme !== 'light' && !!(darkQuery && darkQuery.matches))
    if (dark) host.setAttribute('data-dark', '')
    else host.removeAttribute('data-dark')
  }
  syncTheme()
  if (darkQuery && darkQuery.addEventListener) darkQuery.addEventListener('change', syncTheme)
  new MutationObserver(syncTheme).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })

  // ------------------------------------------------------------ media: what the lightbox and image comments see
  function rendered(el) { var r = el.getBoundingClientRect(); return r.width >= 40 && r.height >= 24 }
  function mediaElements() {
    return Array.prototype.filter.call(root().querySelectorAll('img, video'), function (el) {
      return !(el.localName === 'img' && el.closest('video')) && rendered(el)
    })
  }
  function captionOf(el) {
    var figure = el.closest('figure')
    var cap = figure && figure.querySelector('figcaption')
    // child by child, so a tag chip and the caption text after it do not run together ("TreeTree: …")
    var capText = cap ? Array.prototype.map.call(cap.childNodes, function (n) { return n.textContent.trim() }).filter(Boolean).join(' ') : ''
    var text = capText || el.getAttribute('alt') || el.getAttribute('aria-label') || el.getAttribute('title') || ''
    return text.replace(/\s+/g, ' ').trim()
  }
  function srcOf(el) { return el.currentSrc || el.getAttribute('src') || (el.querySelector && el.querySelector('source') && el.querySelector('source').getAttribute('src')) || '' }
  function hash(text) {  // FNV-1a: a short, stable id for a (possibly megabyte-long data:) src
    var h = 0x811c9dc5
    for (var i = 0; i < text.length; i++) { h ^= text.charCodeAt(i); h = Math.imul(h, 0x01000193) >>> 0 }
    return h.toString(16)
  }
  function srcLabel(src) {
    if (src.indexOf('data:') === 0) return 'inline ' + src.slice(5, src.indexOf(';') > 0 ? src.indexOf(';') : 20) + ', ' + Math.round(src.length * 0.75 / 1024) + ' KB'
    return src
  }
  // A video opens as its current frame (a still you can zoom); a canvas that cannot read it falls back to the poster.
  function frameOf(video) {
    try {
      if (video.readyState >= 2 && video.videoWidth) {
        var canvas = document.createElement('canvas')
        canvas.width = video.videoWidth; canvas.height = video.videoHeight
        canvas.getContext('2d').drawImage(video, 0, 0)
        return canvas.toDataURL('image/png')
      }
    } catch (e) {}
    return video.getAttribute('poster') || ''
  }
  function imageKey(el) {
    var src = srcOf(el), id = hash(src), nth = 0
    Array.prototype.forEach.call(root().querySelectorAll('img, video'), function (other) {
      if (other !== el && srcOf(other) === src && (other.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING)) nth++
    })
    return { src_hash: id, nth: nth, alt: el.getAttribute('alt') || '', caption: captionOf(el), src: srcLabel(src), video: el.localName === 'video' }
  }
  function findImage(key) {
    var seen = 0, found = null
    Array.prototype.some.call(root().querySelectorAll('img, video'), function (el) {
      if (hash(srcOf(el)) !== key.src_hash) return false
      if (seen++ === key.nth) { found = el; return true }
      return false
    })
    return found
  }

  // ------------------------------------------------------------ lightbox (viewerjs)
  var viewer = null, viewerItems = []
  function openLightbox(target) {
    var items = mediaElements()
    var shown = []
    items.forEach(function (el) {
      var src = el.localName === 'video' ? frameOf(el) : srcOf(el)
      if (src) shown.push({ el: el, src: src })
    })
    var index = shown.findIndex(function (item) { return item.el === target })
    if (index < 0) return
    if (viewer) viewer.destroy()
    var gallery = document.createElement('div')
    shown.forEach(function (item) {
      var img = document.createElement('img')
      img.src = item.src
      img.alt = captionOf(item.el) || (item.el.localName === 'video' ? 'video frame' : 'image')
      gallery.appendChild(img)
    })
    viewerItems = shown.map(function (item) { return item.el })
    var many = shown.length > 1
    viewer = new Viewer(gallery, {
      container: lightboxHost,
      zIndex: 2147483550,
      navbar: false,
      title: [1, function (image) { return image.alt + (many ? '  (' + (viewer.index + 1) + ' of ' + viewerItems.length + ')' : '') }],
      toolbar: {
        zoomOut: 1, oneToOne: 1, reset: 1, zoomIn: 1, prev: many ? 1 : 0, next: many ? 1 : 0,
        comment: { show: 1, size: 'large', click: function () { openComposer({ kind: 'image', el: viewerItems[viewer.index] }) } },
      },
      rotatable: false, scalable: false, fullscreen: false, slideOnWheel: false, slideOnTouch: true, zoomOnWheel: true,
      toggleOnDblclick: true, transition: false, loop: true, initialCoverage: 0.92, maxZoomRatio: 40,
      // WHY fit small images up to the viewport: reports are full of small screenshots that are unreadable at 1:1.
      viewed: function () { fitToViewport(viewer) },
      hidden: function () { if (viewer) { viewer.destroy(); viewer = null } },
    })
    mediaChip.classList.remove('on')
    viewer.view(index)
  }
  function fitToViewport(v) {
    var data = v && v.imageData
    if (!data || !data.naturalWidth) return
    var fit = Math.min(window.innerWidth * 0.92 / data.naturalWidth, (window.innerHeight - 120) * 0.92 / data.naturalHeight)
    if (fit > data.ratio + 0.01) v.zoomTo(Math.min(fit, 4))
  }
  // +, - and 0 zoom like an image viewer; viewerjs itself takes ←/→, ↑/↓, Esc, the wheel, pinch and double-click.
  document.addEventListener('keydown', function (event) {
    if (!viewer || !viewer.isShown || composer.classList.contains('on')) return
    if (event.key === '+' || event.key === '=') { viewer.zoom(0.25, true); event.preventDefault() }
    else if (event.key === '-' || event.key === '_') { viewer.zoom(-0.25, true); event.preventDefault() }
    else if (event.key === '0' && !event.ctrlKey && !event.metaKey) { viewer.reset(); fitToViewport(viewer); event.preventDefault() }
  }, true)

  // WHY capture phase and stopImmediatePropagation: zoom behaves the same in every report, so a page's own (older)
  // click-to-zoom never opens a second viewer under ours. Ctrl/Cmd/Shift-click still follows a link round an image.
  document.addEventListener('click', function (event) {
    if (ours(event) || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
    var el = event.target
    if (!el || el.localName !== 'img' || !root().contains(el) || el.closest('video') || !rendered(el)) return
    event.preventDefault()
    event.stopImmediatePropagation()
    openLightbox(el)
  }, true)

  // Hovering an image (or video) shows two chips at its top-right corner: Zoom and Comment.
  var hovered = null, hideTimer = 0
  function placeMediaChip(el) {
    var r = el.getBoundingClientRect(), h = host.getBoundingClientRect()
    mediaChip.style.left = (r.right - h.left - 150) + 'px'
    mediaChip.style.top = (r.top - h.top + 8) + 'px'
    mediaChip.style.width = '142px'
    mediaChip.style.justifyContent = 'flex-end'
  }
  document.addEventListener('mouseover', function (event) {
    if (ours(event)) { clearTimeout(hideTimer); return }
    var el = event.target && event.target.closest && event.target.closest('img, video')
    if (!el || !root().contains(el) || !rendered(el) || (viewer && viewer.isShown)) return
    clearTimeout(hideTimer)
    hovered = el
    placeMediaChip(el)
    mediaChip.classList.add('on')
  })
  document.addEventListener('mouseout', function (event) {
    if (!hovered) return
    var to = event.relatedTarget
    if (to && (to === hovered || to === host || hovered.contains(to))) return
    hideTimer = setTimeout(function () { mediaChip.classList.remove('on'); hovered = null }, 250)
  })
  mediaChip.addEventListener('click', function (event) {
    var act = event.target.getAttribute('data-act')
    if (!hovered || !act) return
    var el = hovered
    mediaChip.classList.remove('on')
    if (act === 'zoom') openLightbox(el)
    else openComposer({ kind: 'image', el: el })
  })

  // ------------------------------------------------------------ text selection → Comment
  var pendingRange = null
  function selectionRange() {
    var sel = window.getSelection && window.getSelection()
    if (!sel || sel.rangeCount === 0 || sel.isCollapsed) return null
    var range = sel.getRangeAt(0)
    if (!root().contains(range.commonAncestorContainer) || !range.toString().trim()) return null
    return range
  }
  function showSelectChip() {
    var range = selectionRange()
    if (!range) { selectChip.classList.remove('on'); return }
    pendingRange = range.cloneRange()
    var rects = range.getClientRects(), last = rects[rects.length - 1] || range.getBoundingClientRect()
    selectChip.style.left = Math.min(window.innerWidth - 110, Math.max(8, last.right - 20)) + 'px'
    selectChip.style.top = Math.min(window.innerHeight - 40, last.bottom + 8) + 'px'
    selectChip.classList.add('on')
  }
  document.addEventListener('mouseup', function (event) { if (!ours(event)) setTimeout(showSelectChip, 0) })
  document.addEventListener('keyup', function (event) { if (!ours(event) && event.shiftKey) showSelectChip() })
  document.addEventListener('selectionchange', function () {
    var sel = window.getSelection()
    if (sel && sel.isCollapsed && !composer.classList.contains('on')) selectChip.classList.remove('on')
  })
  // pointerdown would collapse the selection before the click lands; keep it.
  selectChip.addEventListener('pointerdown', function (event) { event.preventDefault() })
  selectChip.addEventListener('mousedown', function (event) { event.preventDefault() })
  selectChip.addEventListener('click', function () {
    if (pendingRange) openComposer({ kind: 'text', range: pendingRange })
    selectChip.classList.remove('on')
  })

  // ------------------------------------------------------------ composer (new comment, or edit is in the card)
  var draft = null
  function openComposer(target) {
    draft = target
    var what = $('.what', composer)
    if (target.kind === 'text') {
      what.innerHTML = '<p class="quote"></p>'
      what.firstChild.textContent = target.range.toString().trim()
    } else {
      var src = target.el.localName === 'video' ? frameOf(target.el) : srcOf(target.el)
      what.innerHTML = '<div class="thumb"><img alt=""><span></span></div>'
      $('img', what).src = src
      $('span', what).textContent = captionOf(target.el) || 'image'
    }
    var box = $('textarea', composer)
    box.value = ''
    var r = target.kind === 'text' ? target.range.getBoundingClientRect() : target.el.getBoundingClientRect()
    var inLightbox = viewer && viewer.isShown
    var left = inLightbox ? (window.innerWidth - 360) / 2 : Math.min(window.innerWidth - 372, Math.max(12, r.left))
    var top = inLightbox ? window.innerHeight - 280 : (r.bottom + 220 < window.innerHeight ? r.bottom + 10 : Math.max(12, r.top - 210))
    composer.style.left = Math.max(12, left) + 'px'
    composer.style.top = Math.max(12, top) + 'px'
    composer.classList.add('on')
    box.focus()
  }
  function closeComposer() { composer.classList.remove('on'); draft = null }
  function saveDraft() {
    var body = $('textarea', composer).value.trim()
    if (!draft || !body) { closeComposer(); return }
    var comment = { id: 'c' + Date.now().toString(36) + Math.random().toString(36).slice(2, 6), kind: draft.kind, body: body,
                    created: new Date().toISOString() }
    if (draft.kind === 'text') {
      var r = root()
      comment.quote = TextQuoteAnchor.fromRange(r, draft.range)
      try { comment.hint = TextQuoteAnchor.positionFromRange(r, draft.range).start } catch (e) {}
      comment.section = sectionOf(draft.range.startContainer)
    } else {
      comment.image = imageKey(draft.el)
      comment.section = sectionOf(draft.el)
    }
    state.comments.push(comment)
    save()
    closeComposer()
    try { window.getSelection().removeAllRanges() } catch (e) {}
    selectChip.classList.remove('on')
    activeId = comment.id
    setPanelOpen(true)
    refresh()
  }
  composer.addEventListener('click', function (event) {
    var act = event.target.getAttribute('data-act')
    if (act === 'save') saveDraft()
    else if (act === 'cancel') closeComposer()
  })
  composer.addEventListener('keydown', function (event) {
    event.stopPropagation()  // the lightbox's own keys (Esc, arrows) stay out of the textarea
    if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) { event.preventDefault(); saveDraft() }
    else if (event.key === 'Escape') { event.preventDefault(); closeComposer() }
  })
  // The nearest heading above a passage, so the packet says where in the report each comment sits.
  function sectionOf(node) {
    var el = node.nodeType === 1 ? node : node.parentElement
    var heads = root().querySelectorAll('h1, h2, h3, summary')
    var name = ''
    Array.prototype.forEach.call(heads, function (h) {
      if (h === el || (h.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING)) name = h.textContent.replace(/\s+/g, ' ').trim()
    })
    return name.slice(0, 120)
  }

  // ------------------------------------------------------------ anchoring, highlights, markers
  var anchors = {}  // id -> {range} | {el} | null when the passage is no longer on the page
  function anchorAll() {
    var r = root()
    anchors = {}
    state.comments.forEach(function (c) {
      if (c.kind === 'text') {
        var range = null
        try { range = TextQuoteAnchor.toRange(r, c.quote, c.hint != null ? { hint: c.hint } : {}) } catch (e) {}
        anchors[c.id] = range ? { range: range } : null
      } else {
        var el = findImage(c.image)
        anchors[c.id] = el ? { el: el } : null
      }
    })
  }
  function startNode(c) { var a = anchors[c.id]; return a ? (a.range ? a.range.startContainer : a.el) : null }
  function ordered() {
    // document order, comments whose passage is gone at the end in the order they were made
    return state.comments.slice().sort(function (a, b) {
      var na = startNode(a), nb = startNode(b)
      if (!na || !nb) return (na ? -1 : 0) - (nb ? -1 : 0) || 0
      if (na === nb) {
        var ra = anchors[a.id].range, rb = anchors[b.id].range
        return ra && rb ? ra.compareBoundaryPoints(Range.START_TO_START, rb) : 0
      }
      return na.compareDocumentPosition(nb) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1
    })
  }

  var activeId = null
  var hasHighlights = typeof CSS !== 'undefined' && CSS.highlights && typeof Highlight === 'function'
  function draw() {
    var h = host.getBoundingClientRect()
    var r = root().getBoundingClientRect()
    var panelLeft = window.innerWidth - (pushesPage() ? panelState.width : 0)
    var markerX = Math.min(r.right + 5, panelLeft - 27) - h.left
    var all = [], active = []
    overlay.innerHTML = ''
    var taken = []
    ordered().forEach(function (c, i) {
      var a = anchors[c.id]
      if (!a) return
      var rect
      if (a.range) {
        (c.id === activeId ? active : all).push(a.range)
        rect = a.range.getClientRects()[0] || a.range.getBoundingClientRect()
        if (!hasHighlights) {
          Array.prototype.forEach.call(a.range.getClientRects(), function (box) {
            var d = document.createElement('div')
            d.className = 'box'
            d.style.cssText = 'left:' + (box.left - h.left) + 'px;top:' + (box.top - h.top) + 'px;width:' + box.width + 'px;height:' + box.height + 'px'
            overlay.appendChild(d)
          })
        }
      } else {
        rect = a.el.getBoundingClientRect()
        var ring = document.createElement('div')
        ring.className = 'ring' + (c.id === activeId ? ' active' : '')
        ring.style.cssText = 'left:' + (rect.left - h.left - 4) + 'px;top:' + (rect.top - h.top - 4) + 'px;width:' + (rect.width + 8) + 'px;height:' + (rect.height + 8) + 'px'
        overlay.appendChild(ring)
      }
      if (!rect || (!rect.width && !rect.height)) return  // inside a closed <details>: no marker until it opens
      var y = rect.top - h.top - 2
      while (taken.some(function (t) { return Math.abs(t - y) < 24 })) y += 24
      taken.push(y)
      var marker = document.createElement('button')
      marker.type = 'button'
      marker.className = 'marker' + (c.id === activeId ? ' active' : '')
      marker.textContent = String(i + 1)
      marker.title = c.body
      marker.setAttribute('data-id', c.id)
      marker.setAttribute('data-testid', 'rv-marker')
      marker.style.left = markerX + 'px'
      marker.style.top = y + 'px'
      overlay.appendChild(marker)
    })
    if (hasHighlights) {
      CSS.highlights.set(NS, new Highlight(...all))
      CSS.highlights.set(NS + '-active', new Highlight(...active))
    }
  }
  overlay.addEventListener('click', function (event) {
    var id = event.target.getAttribute && event.target.getAttribute('data-id')
    if (!id) return
    activeId = id
    setPanelOpen(true)
    refresh()
    var card = list.querySelector('[data-id="' + id + '"]')
    if (card) card.scrollIntoView({ block: 'nearest' })
  })

  // ------------------------------------------------------------ the panel
  function renderHint() {
    var hint = $('.hint')
    hint.className = storageOk ? 'hint' : 'hint warn'
    hint.textContent = storageOk
      ? 'Select text, or hover an image, to comment. Comments stay in this browser, keyed to this file.'
      : 'This browser blocks storage here: comments last only while this tab is open. Copy them before closing.'
  }
  function renderList() {
    var items = ordered()
    $('.count').textContent = items.length ? ' · ' + items.length : ''
    tab.textContent = items.length ? 'Comments · ' + items.length : 'Comments'
    if (!items.length) {
      list.innerHTML = '<p class="empty">No comments yet.</p>'
      return
    }
    list.innerHTML = ''
    items.forEach(function (c, i) {
      var card = document.createElement('div')
      card.className = 'card' + (c.id === activeId ? ' active' : '')
      card.setAttribute('data-id', c.id)
      card.setAttribute('data-testid', 'rv-card')
      var gone = !anchors[c.id]
      card.innerHTML = '<div class="top"><span class="num">' + (i + 1) + '</span><span class="where"></span>' +
        (gone ? '<span class="orphan">not found on the page</span>' : '') +
        '<span class="tools"><button class="quiet" type="button" data-act="edit">Edit</button>' +
        '<button class="quiet" type="button" data-act="delete" data-testid="rv-delete">Delete</button></span></div>' +
        (c.kind === 'text' ? '<p class="quote"></p>' : '<div class="thumb"><img alt=""><span></span></div>') +
        '<div class="text"></div>'
      $('.where', card).textContent = c.section || ''
      if (c.kind === 'text') $('.quote', card).textContent = c.quote.exact.trim()
      else {
        var el = anchors[c.id] && anchors[c.id].el
        var thumb = $('img', card)
        if (el) thumb.src = el.localName === 'video' ? (el.getAttribute('poster') || '') : srcOf(el)
        else thumb.remove()
        $('.thumb span', card).textContent = c.image.caption || c.image.alt || c.image.src
      }
      $('.text', card).textContent = c.body
      list.appendChild(card)
    })
  }
  list.addEventListener('click', function (event) {
    var card = event.target.closest('.card')
    if (!card) return
    var id = card.getAttribute('data-id')
    var comment = state.comments.find(function (c) { return c.id === id })
    var act = event.target.getAttribute('data-act')
    if (act === 'delete') {
      state.comments = state.comments.filter(function (c) { return c.id !== id })
      save(); refresh(); return
    }
    if (act === 'edit') {
      var text = $('.text', card)
      text.innerHTML = '<textarea aria-label="Edit comment"></textarea><div class="actions"><button type="button" data-act="cancel-edit">Cancel</button>' +
        '<button class="primary" type="button" data-act="save-edit">Save</button></div>'
      $('textarea', text).value = comment.body
      $('textarea', text).focus()
      return
    }
    if (act === 'save-edit') {
      var value = $('textarea', card).value.trim()
      if (value) { comment.body = value; comment.edited = new Date().toISOString(); save() }
      refresh(); return
    }
    if (act === 'cancel-edit') { refresh(); return }
    if (event.target.closest('textarea')) return
    activeId = id
    refresh()
    var a = anchors[id]
    var target = a && (a.el || (a.range.startContainer.nodeType === 1 ? a.range.startContainer : a.range.startContainer.parentElement))
    if (target) target.scrollIntoView({ block: 'center', behavior: 'smooth' })
  })
  list.addEventListener('keydown', function (event) {
    if (event.target.localName !== 'textarea') return
    if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) { event.preventDefault(); $('[data-act=save-edit]', event.target.closest('.card')).click() }
    else if (event.key === 'Escape') { event.preventDefault(); refresh() }
  })
  overallBox.value = state.overall
  overallBox.addEventListener('input', function () { state.overall = overallBox.value; save() })

  // WHY the page gets right padding while the panel is open (wide screens only): the panel never covers the text
  // being commented on, the same as Obsidian's right sidebar.
  // GUTTER is the strip left between the text and the panel for the margin markers.
  var pagePadding = document.documentElement.style.paddingRight
  var GUTTER = 32
  function pushesPage() { return panelState.open && window.innerWidth > 640 }
  function layout() {
    panel.hidden = !panelState.open
    tab.hidden = panelState.open
    panel.style.width = panelState.width + 'px'
    document.documentElement.style.paddingRight = pushesPage() ? (panelState.width + GUTTER) + 'px' : pagePadding
  }
  function setPanelOpen(open) { panelState.open = open; savePanel(); layout(); draw() }
  $('[data-act=fold]').addEventListener('click', function () { setPanelOpen(false) })
  tab.addEventListener('click', function () { setPanelOpen(true) })

  // Drag the panel's left edge; the width is remembered (Zach's rule: every side panel resizes, remembers, folds).
  var resizer = $('.resizer')
  resizer.addEventListener('pointerdown', function (event) {
    event.preventDefault()
    resizer.setPointerCapture(event.pointerId)
    resizer.classList.add('dragging')
    var startX = event.clientX, startW = panelState.width
    function move(e) { panelState.width = clampWidth(startW + (startX - e.clientX)); layout() }
    function up() {
      resizer.classList.remove('dragging')
      resizer.removeEventListener('pointermove', move)
      resizer.removeEventListener('pointerup', up)
      resizer.removeEventListener('pointercancel', up)
      savePanel(); draw()
    }
    resizer.addEventListener('pointermove', move)
    resizer.addEventListener('pointerup', up)
    resizer.addEventListener('pointercancel', up)
  })

  // ------------------------------------------------------------ Copy feedback for AI
  function readMeta() {
    var el = document.getElementById('report-meta')
    if (!el) return null
    try { return JSON.parse(el.textContent) } catch (e) { return null }
  }
  function reportPath() {
    return location.protocol === 'file:' ? decodeURIComponent(location.pathname) : location.href
  }
  function quoteLines(text) {
    return text.trim().split(/\n+/).map(function (line) { return '> ' + line.replace(/\s+/g, ' ').trim() }).filter(function (l) { return l !== '> ' })
  }
  function packet() {
    var meta = readMeta()
    var title = (meta && meta.title) || document.title || location.pathname.split('/').pop()
    var lines = ['# Review feedback: ' + title, '', 'Report: ' + reportPath()]
    if (meta) {
      var facts = [['Type', meta.type], ['Repo', meta.repo], ['Branch', meta.branch], ['Where', meta.where]]
        .filter(function (f) { return f[1] }).map(function (f) { return f[0] + ': ' + f[1] })
      if (facts.length) lines.push(facts.join(' · '))
      if (meta.verdict) lines.push('Verdict: ' + meta.verdict)
    } else {
      lines.push('Report meta: none (an untyped report)')
    }
    var items = ordered()
    lines.push('', '## Comments (' + items.length + ')', '')
    if (!items.length) lines.push('_No comments._', '')
    items.forEach(function (c, i) {
      var where = c.section ? ' · in "' + c.section + '"' : ''
      var gone = anchors[c.id] ? '' : ' · passage no longer found on the page'
      lines.push('### ' + (i + 1) + where + gone, '')
      if (c.kind === 'text') lines.push.apply(lines, quoteLines(c.quote.exact))
      else {
        var label = c.image.alt || c.image.caption || 'untitled'
        lines.push('> [' + (c.image.video ? 'video frame' : 'image') + '] ' + label + ' (' + c.image.src + ')')
        if (c.image.caption && c.image.caption.indexOf(label) === -1) lines.push('> caption: ' + c.image.caption)
      }
      lines.push('', c.body, '')
    })
    lines.push('## Overall note', '', state.overall.trim() || '_None._', '')
    return lines.join('\n')
  }
  function showToast(text) {
    toast.textContent = text
    toast.classList.add('on')
    clearTimeout(showToast.timer)
    showToast.timer = setTimeout(function () { toast.classList.remove('on') }, 1800)
  }
  function copyPacket() {
    var text = packet()
    var done = function () { showToast('Feedback copied as Markdown · ' + state.comments.length + ' comment' + (state.comments.length === 1 ? '' : 's')) }
    var fallback = function () {
      var area = document.createElement('textarea')
      area.value = text
      area.style.cssText = 'position:fixed;opacity:0'
      shadow.appendChild(area); area.select()
      try { document.execCommand('copy') } catch (e) {}
      area.remove(); done()
    }
    try { navigator.clipboard.writeText(text).then(done, fallback) } catch (e) { fallback() }
  }
  $('[data-act=copy]').addEventListener('click', copyPacket)
  window.__reportReviewLayer.packet = packet

  // ------------------------------------------------------------ keep it all in place as the page moves
  function refresh() { anchorAll(); renderList(); draw() }
  var drawTimer = 0, anchorTimer = 0
  var soon = function () { clearTimeout(drawTimer); drawTimer = setTimeout(draw, 60) }
  var reanchor = function () { clearTimeout(anchorTimer); anchorTimer = setTimeout(refresh, 250) }
  window.addEventListener('resize', function () { panelState.width = clampWidth(panelState.width); layout(); soon() })
  document.addEventListener('toggle', soon, true)
  document.addEventListener('load', soon, true)
  if (window.ResizeObserver) new ResizeObserver(soon).observe(root())
  // A report that re-renders (a JS app) moves its text; the quotes re-anchor against the new DOM.
  new MutationObserver(function (records) {
    if (records.some(function (rec) { return rec.target !== host })) reanchor()
  }).observe(root(), { childList: true, subtree: true, characterData: true })
  document.addEventListener('keydown', function (event) {
    if (event.key === 'Escape' && composer.classList.contains('on')) closeComposer()
  })

  renderHint()
  layout()
  refresh()
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(soon)
})()
