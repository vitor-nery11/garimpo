import { PROSPECTING_CATALOG } from '../data/mockData';
import type {
  Lead,
  ProspectingCandidate,
  SiteDiagnostic,
} from '../types/garimpo';

export function generateDynamicCandidates(
  city: string,
  niche: string,
  limit: number,
  existingLeads: Lead[]
): ProspectingCandidate[] {
  const cleanCity = city.trim() || 'São Paulo';
  const cleanNiche = niche.trim() || 'Clínica Odontológica';
  const existingNames = new Set(existingLeads.map((l) => l.companyName.toLowerCase()));

  const matchingCatalog = PROSPECTING_CATALOG.filter((item) => {
    const cityMatch =
      !city.trim() ||
      item.city.toLowerCase().includes(cleanCity.toLowerCase()) ||
      item.neighborhood.toLowerCase().includes(cleanCity.toLowerCase());
    const nicheMatch =
      !niche.trim() || item.niche.toLowerCase().includes(cleanNiche.toLowerCase());
    return cityMatch && nicheMatch;
  });

  const prefixes = [
    'Centro',
    'Clínica',
    'Espaço',
    'Grupo',
    'Studio',
    'Instituto',
    'Oficina',
    'Rede',
    'Casa',
    'Soluções',
    'Prime',
    'Ateliê',
  ];
  const suffixes = [
    'Prime',
    'Integrada',
    'Premium',
    'Brasil',
    'Moderna',
    'Master',
    'Nova Era',
    'Excelência',
    'Avançada',
    'Pro',
    'Express',
    'Popular',
  ];
  const neighborhoods = ['Centro', 'Jardins', 'Vila Nova', 'Boa Vista', 'Santa Cruz', 'Industrial'];
  const diagnostics: SiteDiagnostic[] = [
    'sem_site',
    'so_instagram',
    'sem_site',
    'possui_site',
    'so_instagram',
    'sem_site',
  ];

  const combined: ProspectingCandidate[] = matchingCatalog.map((item) => ({
    ...item,
    alreadyQueued: existingNames.has(item.companyName.toLowerCase()),
  }));

  let idx = 0;
  while (combined.length < limit) {
    const prefix = prefixes[idx % prefixes.length];
    const suffix = suffixes[(idx * 3 + 1) % suffixes.length];
    const neighborhood = neighborhoods[(idx * 2) % neighborhoods.length];
    const diagnostic = diagnostics[idx % diagnostics.length];
    const shortNiche = cleanNiche.split(' ')[0] || 'Comercial';
    const companyName = `${prefix} ${shortNiche} ${suffix} ${idx + 1}`;
    const slug = companyName
      .toLowerCase()
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .replace(/[^a-z0-9]+/g, '');

    const rating = Number((4.3 + ((idx * 7) % 7) * 0.1).toFixed(1));
    const reviewsCount = 24 + ((idx * 19) % 180);
    const isFreeSite = diagnostic === 'so_instagram' && idx % 2 === 1;
    const leadScore =
      diagnostic === 'possui_site'
        ? 30
        : Math.min(
            98,
            (isFreeSite ? 36 : diagnostic === 'sem_site' ? 34 : 32) +
              (rating >= 4.7 ? 14 : 10) +
              20 +
              18 +
              7 +
              5
          );
    const temperature =
      diagnostic === 'possui_site' ? 'frio' : leadScore >= 75 ? 'quente' : 'morno';
    const scoreReasons =
      diagnostic === 'possui_site'
        ? ['Já possui site próprio', `Nota ${rating.toFixed(1)}★`]
        : [
            isFreeSite
              ? 'Site gratuito (alta chance de upgrade)'
              : diagnostic === 'sem_site'
                ? 'Sem site no Google'
                : 'Só Instagram/Bio (sem site próprio)',
            `Negócio consolidado (${reviewsCount} aval.)`,
            'WhatsApp ativo',
            'Celular direto',
          ];

    combined.push({
      id: `gen-${Date.now()}-${idx}`,
      companyName,
      niche: cleanNiche,
      city: cleanCity,
      neighborhood,
      phone: `55119${String(81000000 + idx * 13791).slice(0, 8)}`,
      diagnostic,
      websiteUrl:
        diagnostic === 'possui_site'
          ? `https://${slug}.com.br`
          : isFreeSite
            ? `https://${slug}.wixsite.com/inicio`
            : undefined,
      instagramHandle: diagnostic === 'so_instagram' && !isFreeSite ? `@${slug}` : undefined,
      mapsUrl: `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${companyName} ${cleanCity}`)}`,
      rating,
      reviewsCount,
      hasWhatsapp: true,
      alreadyQueued: existingNames.has(companyName.toLowerCase()),
      isMobilePhone: true,
      isFreeSite,
      weakSite: false,
      siteIssues: [],
      businessStatus: 'active',
      leadScore,
      temperature,
      scoreReasons,
    });
    idx += 1;
  }

  return combined.slice(0, limit).sort((a, b) => b.leadScore - a.leadScore);
}
