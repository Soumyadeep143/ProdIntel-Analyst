// Static frame for the first paint.
//
// The dashboard is a client-rendered SPA, so without this the largest element on
// the page only exists once React has mounted: measured LCP was 10-18s on the
// mobile lab profile, against an FCP of ~3s. This renders the shell — brand,
// navigation, hero copy, the four metric cards and a chart placeholder — into
// dist/index.html at build time, using the app's own class names so the built
// stylesheet styles it. React then replaces it with the live app.
//
// Deliberately written with createElement and no hooks: it must render in Node
// with no browser, no data and no API calls.
import { createElement as h } from 'react'

const nav = ['Overview', 'Ask', 'Knowledge', 'Research']

const railItem = (label, active) => h('div', {
  key: label,
  className: 'rail-item',
  'aria-current': active ? 'page' : undefined,
  style: { pointerEvents: 'none' },
}, label)

const kpi = (label) => h('div', { className: 'kpi', key: label }, [
  h('span', { className: 'kpi-head', key: 'h' }, label),
  h('span', { className: 'kpi-value', key: 'v', style: { color: 'rgba(233,238,250,0.25)' } }, '—'),
  h('span', { className: 'kpi-foot', key: 'f', style: { color: 'rgba(117,132,156,0.7)' } }, 'Loading…'),
])

export function renderShell() {
  return h('div', { className: 'shell', 'data-prerendered': 'true' }, [
    h('aside', { className: 'rail', key: 'rail', 'aria-hidden': 'true' }, [
      h('div', { className: 'rail-brand', key: 'brand' }, [
        h('span', { className: 'brand-mark', key: 'm' }, 'Pi'),
        h('span', { className: 'brand-text', key: 't' }, [
          h('span', { className: 'brand-name', key: 'n' }, 'ProdIntel'),
          h('span', { className: 'brand-sub', key: 's' }, 'Analyst'),
        ]),
      ]),
      h('nav', { className: 'rail-nav', key: 'nav' }, nav.map((label, index) => railItem(label, index === 0))),
    ]),
    h('div', { className: 'main', key: 'main' }, [
      h('header', { className: 'appbar', key: 'appbar' }, [
        h('span', { className: 'brand-mark', key: 'm', 'aria-hidden': 'true' }, 'Pi'),
        h('div', { className: 'appbar-titles', key: 'titles' }, [
          h('span', { className: 'appbar-title', key: 't' }, 'Overview'),
          h('span', { className: 'appbar-sub', key: 's' }, 'Loading the workspace…'),
        ]),
      ]),
      h('main', { className: 'content', key: 'content' }, [
        h('section', { className: 'hero', key: 'hero' }, [
          h('div', { className: 'hero-media', 'aria-hidden': 'true', key: 'media' }),
          h('div', { className: 'hero-inner', key: 'inner' }, [
            h('div', { className: 'hero-copy', key: 'copy' }, [
              h('span', { className: 'eyebrow', key: 'e' }, 'Grounded product intelligence'),
              h('h1', { className: 'display', key: 'h1' }, 'Every answer, traceable to your own evidence.'),
              h('p', { className: 'lede', key: 'p' },
                'Ask across support tickets, issues, PRDs, release notes and customer research. '
                + 'Retrieval runs first, the model only sees what was retrieved, and each claim carries '
                + 'the document it came from.'),
            ]),
            h('div', { className: 'hero-metrics', key: 'metrics' }, ['Documents', 'Chunks', 'Questions', 'Avg latency']
              .map((label) => h('div', { className: 'hero-metric', key: label }, [
                h('span', { key: 's' }, label),
                h('strong', { key: 'v', style: { color: 'rgba(233,238,250,0.3)' } }, '—'),
              ]))),
          ]),
        ]),
        h('div', { className: 'kpi-grid', key: 'kpis' }, ['Documents', 'Indexed chunks', 'Questions answered', 'Answer latency'].map(kpi)),
        h('section', { className: 'card', key: 'chart' }, [
          h('div', { className: 'card-header', key: 'h' }, [
            h('div', { className: 'stack', key: 'stack', style: { gap: 2 } }, [
              h('h2', { className: 'card-title', key: 't' }, 'Question volume'),
              h('p', { className: 'card-subtitle', key: 's' }, 'Questions per day, last 14 days'),
            ]),
          ]),
          h('div', { className: 'card-body', key: 'b' }, [
            h('div', { key: 'sk', style: { height: 190, borderRadius: 10, background: 'rgba(151,168,194,0.07)' } }),
          ]),
        ]),
      ]),
    ]),
  ])
}

export default renderShell
