// The competitor analysis as a file the founder can keep: one HTML page that
// opens in any browser and prints cleanly. It holds the same facts as the card.
import type { CompetitorTier, GraphData, InterviewNote } from '@/lib/types';

type Foresight = GraphData['competitor_foresight'];
export type Competitor = Foresight['named_competitors'][number];
export type Grounding = Foresight['market_grounding'][number];

export const TIER_ORDER: Array<{ tier: CompetitorTier; label: string }> = [
  { tier: 'MNC_INCUMBENT', label: 'Big companies' },
  { tier: 'TRADITIONAL_BUSINESS', label: 'Local businesses' },
  { tier: 'LOCAL_HABIT', label: 'What people do on their own' },
  { tier: 'STARTUP', label: 'Newer companies' },
  { tier: 'WEB_FOUND', label: 'Found on the web' },
];

export const GROUNDING_NAME: Record<Grounding['source_family'], string> = {
  WEB_PAGE: 'Page about this idea', YC: 'Startup list', INC42: 'News', LOCAL_WORKFLOW: 'Talk to buyers', FOUNDER_RESEARCH: 'Your research',
};

export const TIMELINE_LABELS = {
  months_down_the_line: 'Next few months',
  years_down_the_line: '2 to 5 years',
  decades_down_the_line: '10 years',
} as const;

export const WEB_LABEL = {
  found: { text: 'Found online', tone: 'text-emerald-700' },
  not_found: { text: 'Not found online', tone: 'text-red-700' },
  not_checked: { text: 'Not checked', tone: 'text-amber-700' },
} as const;

/** "2 would buy, 5 would not, 1 unsure" */
export function talkCount(interviews: InterviewNote[]): string {
  if (interviews.length === 0) return 'none yet';
  const count = (answer: InterviewNote['answer']) => interviews.filter((note) => note.answer === answer).length;
  return `${count('would_buy')} would buy, ${count('would_not')} would not, ${count('unsure')} unsure`;
}

/** The questions a competitor card answers, without the ones an older board lacks. */
export function competitorAnswers(competitor: Competitor): Array<[string, string]> {
  return [
    ['Why buyers pick it', competitor.why_buyers_pick_it],
    ['Where it falls short', competitor.where_it_falls_short],
    ['What you should do', competitor.founder_move],
    ['What to find out', competitor.current_signal || competitor.recent_product_or_market_move],
  ].filter((row): row is [string, string] => Boolean(row[1]));
}

/** Only a page the web check found counts as a source. A general site is a place to search, also on older boards. */
export function groundingBadge(grounding: Grounding) {
  if (grounding.source_family === 'WEB_PAGE') return { text: 'found for your idea', tone: 'text-emerald-700', link: 'Open the page' };
  if (grounding.source_url) return { text: 'place to search, not proof', tone: 'text-zinc-500', link: 'Open the site' };
  return { text: 'do this yourself', tone: 'text-amber-700', link: '' };
}

export function evidenceText(competitor: Competitor): string {
  if (competitor.evidence_url) return 'See source';
  if (competitor.evidence_status === 'SOURCE_LINKED') return 'Has a source';
  if (competitor.evidence_source.startsWith('Suggested by AI')) return 'Suggested by AI, not checked';
  return 'Check with real buyers';
}

const STATUS_TEXT = { Active: 'Still operating', Public: 'Public', Acquired: 'Acquired', Inactive: 'Shut down' } as const;

/** Board text comes from a model and the web, so none of it may reach the file as markup. */
function escapeHtml(value: unknown): string {
  return String(value ?? '').replace(/[&<>"']/g, (character) => `&#${character.charCodeAt(0)};`);
}

function paragraph(value: string | undefined, className = ''): string {
  return value?.trim() ? `<p${className && ` class="${className}"`}>${escapeHtml(value)}</p>` : '';
}

function link(url: string | undefined, label: string): string {
  return url && /^https?:\/\//i.test(url) ? `<a href="${escapeHtml(url)}">${escapeHtml(label)}</a>` : '';
}

function competitorHtml(competitor: Competitor): string {
  const answers = competitorAnswers(competitor).map(([label, text]) => `<dt>${label}</dt><dd>${escapeHtml(text)}</dd>`).join('');
  const web = competitor.web_status && (competitor.web_status !== 'not_checked' || competitor.web_note)
    ? `<p class="small"><b>${WEB_LABEL[competitor.web_status].text}</b>${competitor.web_checked_on ? ` on ${escapeHtml(competitor.web_checked_on)}` : ''}. ${escapeHtml(competitor.web_note)} ${link(competitor.web_url, 'Open the page')}${competitor.web_price ? `<br>A price on that page: <b>${escapeHtml(competitor.web_price)}</b>. It may be for a different product.` : ''}</p>`
    : '';
  return `<article><h4>${escapeHtml(competitor.name)}${typeof competitor.strength === 'number' ? ` <span>Strength ${competitor.strength}/100</span>` : ''}</h4>${paragraph(competitor.what_it_does, 'small')}${competitor.why_buyers_pick_it ? '' : paragraph(competitor.competitive_pressure)}${answers && `<dl>${answers}</dl>`}${web}<p class="small">${escapeHtml(competitor.india_relevance)} <b>${link(competitor.evidence_url, 'See source') || evidenceText(competitor)}</b></p></article>`;
}

function competitorsHtml(competitors: Competitor[]): string {
  // Boards saved before tiers existed have one flat list.
  if (!competitors.some((competitor) => competitor.tier)) return competitors.map(competitorHtml).join('');
  return TIER_ORDER.map(({ tier, label }) => {
    const rows = competitors.filter((competitor) => competitor.tier === tier);
    return rows.length ? `<h3>${label}</h3>${rows.map(competitorHtml).join('')}` : '';
  }).join('');
}

const STYLES = `body{font:15px/1.6 Inter,system-ui,-apple-system,"Segoe UI",sans-serif;color:#111827;max-width:760px;margin:0 auto;padding:40px 24px}h1{font-size:26px;line-height:1.25;letter-spacing:-.03em;margin:4px 0 24px}h2{font-size:18px;margin:32px 0 8px;padding-top:16px;border-top:1px solid #e5e7eb}h3{font-size:14px;margin:20px 0 8px}h4{font-size:15px;margin:0 0 4px}h4 span{font-size:12px;color:#52525b;font-weight:600;margin-left:6px}p{margin:6px 0}article{border:1px solid #e5e7eb;border-radius:10px;padding:12px 16px;margin:10px 0;break-inside:avoid}dl{margin:8px 0;display:grid;grid-template-columns:150px 1fr;gap:4px 12px}dt{font-weight:700}dd{margin:0}a{color:inherit}.small{font-size:13px;color:#52525b}@media(max-width:560px){dl{grid-template-columns:1fr}dd{margin-bottom:6px}}@media print{body{padding:0}}`;

export function competitorReportHtml(idea: string, data: Foresight, interviews: InterviewNote[]): string {
  const cases = [...(data.real_cases ?? [])].sort((a, b) => b.similarity - a.similarity);
  const parts = (data.confidence_parts ?? []).map((part) => `<li><b>${escapeHtml(part.label)}: ${part.points} of ${part.out_of}.</b> ${escapeHtml(part.detail)}</li>`).join('');
  const evidence = data.evidence_level
    ? `<h2>How much real evidence we have: ${data.confidence ?? '–'}/100 (${data.evidence_level})</h2><p><b>Real talks:</b> ${talkCount(interviews)}</p><p class="small">This score measures how much evidence you have, not how good the idea is.</p>${paragraph(data.evidence_note)}${parts && `<ul>${parts}</ul>`}`
    : '';
  const durability = data.durability && typeof data.durability.score === 'number'
    ? `<h2>Can it last${data.sector_label ? ` · ${escapeHtml(data.sector_label)}` : ''}: ${data.durability.score}/100</h2>${paragraph(data.durability.note)}`
    : '';
  const tried = cases.length
    ? cases.map((item) => `<article><h4>${escapeHtml(item.name)} <span>${STATUS_TEXT[item.status] ?? ''}</span></h4>${paragraph([item.batch || (item.launched_year ? `founded ${item.launched_year}` : ''), item.regions[0], item.industry].filter(Boolean).join(' · '), 'small')}${paragraph(item.one_liner || item.description)}<p class="small">Match ${Math.round(item.similarity * 100)}% ${link(item.source_url || item.website, item.source_type) || item.source_type}</p></article>`).join('')
    : '<p>We found no close match in our lists of real companies (YC and Wikidata). The lists are not complete, so look for local businesses too.</p>';
  const next = data.market_grounding.map((item) => `<article><h4>${GROUNDING_NAME[item.source_family]} <span>${groundingBadge(item).text}</span></h4>${paragraph(item.source_reference)}${paragraph(item.claim_or_research_angle, 'small')}${link(item.source_url, groundingBadge(item).link)}</article>`).join('');
  const timeline = (Object.keys(TIMELINE_LABELS) as Array<keyof typeof TIMELINE_LABELS>).map((key) => `<dt>${TIMELINE_LABELS[key]}</dt><dd>${escapeHtml(data.foresight_timeline[key])}</dd>`).join('');

  return `<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Competitor analysis: ${escapeHtml(idea)}</title><style>${STYLES}</style></head><body>
<p class="small">Prudex competitor analysis</p><h1>${escapeHtml(idea)}</h1>
<p><b>How crowded it is: ${data.saturation_index}/100.</b> Strength of rivals ${data.incumbent_strength}. Number of rivals ${data.category_density}.</p>${paragraph(data.saturation_formula, 'small')}
${evidence}${durability}
<h2>How to stand out</h2>${paragraph(data.standout_wedge)}
<h2>What buyers choose today</h2>${paragraph(data.web_check?.note, 'small')}${paragraph(data.competitor_note, 'small')}${competitorsHtml(data.named_competitors)}
<h2>Companies that tried this</h2>${tried}
<h2>Where to look next</h2>${next}
<h2>What may happen next</h2><dl>${timeline}</dl>
</body></html>`;
}

export function downloadCompetitorReport(idea: string, data: Foresight, interviews: InterviewNote[]): void {
  const slug = idea.toLowerCase().replace(/[^a-z0-9]+/g, '-').slice(0, 50).replace(/^-+|-+$/g, '');
  const url = URL.createObjectURL(new Blob([competitorReportHtml(idea, data, interviews)], { type: 'text/html;charset=utf-8' }));
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = `competitor-analysis${slug && `-${slug}`}.html`;
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  // Some browsers start reading the file after the click returns.
  window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
