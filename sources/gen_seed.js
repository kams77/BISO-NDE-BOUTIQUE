// Génère les données de démonstration de BNB (Boutique nde Biso).
// Toutes les boutiques, personnes et commandes sont fictives.
const fs = require('fs');
const NOW = Date.UTC(2026, 11, 3, 11, 0, 0); // 3 déc. 2026, 12 h à Kinshasa
const D = 86400000;
const t = (days, h = 0) => Math.round(NOW - days * D + h * 3600000);

const config = {
  rate: 2260, cur: 'USD', grace: 7, stellar: { cosignAbove: 100, escrowDays: 14 }, announce: { text: '', active: false }, support: { phone: '+243 81 555 0100' }, recover: { pct: 30, scope: 'articles', fallbackDays: 30 },
  plans: {
    essentiel: { name: 'Essentiel', price: 10, commission: 10, maxShops: 1, maxProducts: 50, maxUsers: 2 },
    pro: { name: 'Pro', price: 25, commission: 8, maxShops: 3, maxProducts: 500, maxUsers: 10 },
    entreprise: { name: 'Entreprise', price: 60, commission: 6, maxShops: 15, maxProducts: 0, maxUsers: 0 }
  }
};

const K = (rccm, idnat, nif, piece, tel) => ({ rccm: !!rccm, idnat: !!idnat, nif: !!nif, piece: !!piece, tel: !!tel });
const shops = [
  { id: 's1', name: 'Maison Elamba', type: 'detail', plan: 'pro', commune: 'Gombe', phone: '+243 81 555 0101', color: '#1f3fd6', desc: 'Prêt-à-porter femme et homme, coupes modernes et pièces en wax.', status: 'active', listed: true, paidUntil: t(-25), created: t(120), kyc: K(1,1,1,1,1) },
  { id: 's2', name: 'Kin Wax Atelier', type: 'atelier', plan: 'essentiel', commune: 'Bandalungwa', phone: '+243 82 555 0202', color: '#e2461b', desc: 'Couture sur mesure et pièces prêtes à porter en pagne wax.', status: 'active', listed: true, paidUntil: t(3), created: t(95), kyc: K(1,1,1,1,1) },
  { id: 's3', name: 'Sapologie Store', type: 'detail', plan: 'entreprise', commune: 'Kintambo', phone: '+243 99 555 0303', color: '#3a3f8f', desc: 'Costumes, chemises et souliers pour les sapeurs exigeants.', status: 'active', listed: true, paidUntil: t(-28), created: t(80), kyc: K(1,1,1,1,1) },
  { id: 's4', name: 'Dépôt Matonge Mode', type: 'grossiste', plan: 'pro', commune: 'Kalamu', phone: '+243 84 555 0404', color: '#d9a21b', desc: 'Vente en gros et au détail : jeans, t-shirts, baskets, robes.', status: 'active', listed: true, paidUntil: t(-29), created: t(60), kyc: K(1,1,1,1,1) },
  { id: 's6', name: 'Quincaillerie La Fondation', type: 'quincaillerie', plan: 'pro', commune: 'Limete', phone: '+243 81 555 0606', color: '#b45309', desc: 'Matériaux de construction, outillage, plomberie et électricité. Devis pour les chantiers.', status: 'active', listed: true, paidUntil: t(-20), created: t(70), kyc: K(1,1,1,1,1) },
  { id: 's7', name: 'Ets Mbote Matériaux', type: 'quincaillerie', plan: 'essentiel', commune: 'Kimbanseke', phone: '+243 85 555 0707', color: '#475569', desc: 'Ciment, clous et équipement de chantier au meilleur prix.', status: 'active', listed: true, paidUntil: t(-12), created: t(40), kyc: K(1,1,1,1,1) },
  { id: 's5', name: 'Petits Bilamba', type: 'detail', plan: 'essentiel', commune: 'Lemba', phone: '+243 85 555 0505', color: '#4a8fe0', desc: 'Vêtements pour enfants de 0 à 12 ans.', status: 'attente', listed: true, paidUntil: t(-30), created: t(1), kyc: K(1,1,0,1,0) }
];

// Comptes : un forfait par compte, un ou plusieurs établissements (Essentiel 1, Pro 3, Entreprise 15).
const accounts = [
  { id: 'c1', name: 'Groupe Elamba', owner: 'Chantal M.', phone: '+243 81 555 0101', plan: 'pro', paidUntil: t(-25), created: t(120), loyalty: { on: true, per: 1, block: 100, val: 5, market: true } },
  { id: 'c2', name: 'Kin Wax Atelier', owner: 'Mama Josée', phone: '+243 82 555 0202', plan: 'essentiel', paidUntil: t(3), created: t(95) },
  { id: 'c3', name: 'Sapologie Group', owner: 'Hervé S.', phone: '+243 99 555 0303', plan: 'entreprise', paidUntil: t(-28), created: t(80) },
  { id: 'c4', name: 'Dépôt Matonge Mode', owner: 'Papa Didier', phone: '+243 84 555 0404', plan: 'pro', paidUntil: t(-29), created: t(60) },
  { id: 'c5', name: 'Petits Bilamba', owner: 'Béatrice L.', phone: '+243 85 555 0505', plan: 'essentiel', paidUntil: t(-30), created: t(1) },
  { id: 'c6', name: 'La Fondation', owner: 'Jean-Pierre T.', phone: '+243 81 555 0606', plan: 'pro', paidUntil: t(-20), created: t(70) },
  { id: 'c7', name: 'Ets Mbote', owner: 'Maman Thérèse', phone: '+243 85 555 0707', plan: 'essentiel', paidUntil: t(-12), created: t(40) }
];
const ACC = { s1: 'c1', s2: 'c2', s3: 'c3', s4: 'c4', s5: 'c5', s6: 'c6', s7: 'c7' };
shops.forEach(s => { s.accountId = ACC[s.id]; delete s.plan; delete s.paidUntil; });
shops.push(
  { id: 's8', accountId: 'c1', name: 'Elamba Homme', type: 'detail', commune: 'Lingwala', phone: '+243 81 555 0808', color: '#0e7c86', desc: 'Chemises, chinos et polos pour homme, du bureau au mariage.', status: 'active', listed: true, created: t(50), kyc: K(1,1,1,1,1) },
  { id: 's9', accountId: 'c1', name: 'Quincaillerie Elamba', type: 'quincaillerie', commune: 'Ngaliema', phone: '+243 81 555 0909', color: '#c2410c', desc: 'Ciment, peinture et plomberie pour les chantiers de Ngaliema.', status: 'active', listed: true, created: t(30), kyc: K(1,1,1,1,1) },
  { id: 's11', accountId: 'c3', name: 'Dépôt Sapologie Limete', type: 'depot', commune: 'Limete', phone: '+243 99 555 1111', color: '#334155', desc: 'Stock central des boutiques Sapologie : réceptions fournisseurs et transferts vers Kintambo et Gombe.', status: 'active', listed: false, created: t(40), kyc: K(1,1,1,1,1) },
  { id: 's10', accountId: 'c3', name: 'Sapologie Sur Mesure', type: 'atelier', commune: 'Gombe', phone: '+243 99 555 1010', color: '#5b2a86', desc: 'Costumes et gilets coupés à vos mesures par les tailleurs de Sapologie.', status: 'active', listed: true, created: t(45), kyc: K(1,1,1,1,1) }
);

const V = (sizes, c, qs) => sizes.map((s, i) => ({ s: String(s), c, q: qs[i] }));
const P = (id, shopId, name, cat, kind, color, wax, price, variants, desc, extra = {}) =>
  ({ id, shopId, name, cat, kind, color, wax, price, variants, desc, published: true, created: t(60 - Number(id.slice(1))), ...extra });

const products = [
  P('p01', 's1', 'Robe portefeuille wax Mbote', 'femme', 'robe', '#e2461b', true, 45, V(['S', 'M', 'L'], 'Rouge', [3, 4, 2]), 'Robe portefeuille mi-longue en wax hollandais, ceinture à nouer.'),
  P('p02', 's1', 'Chemise lin col mao', 'homme', 'chemise', '#e8e1cf', false, 32, V(['M', 'L', 'XL'], 'Écru', [4, 5, 3]), 'Lin léger, idéal pour la chaleur de Kinshasa.'),
  P('p03', 's1', 'Jupe crayon', 'femme', 'jupe', '#232229', false, 28, V(['S', 'M', 'L'], 'Noir', [1, 4, 0]), 'Jupe crayon stretch, longueur genou.'),
  P('p04', 's1', 'Blazer femme ajusté', 'femme', 'costume', '#6b2d5c', false, 65, V(['S', 'M'], 'Prune', [1, 1]), 'Blazer cintré doublé, bouton unique.'),
  P('p05', 's1', 'Sac cabas cuir', 'accessoires', 'sac', '#8a4b22', false, 38, V(['Unique'], 'Cognac', [3]), 'Cuir pleine fleur, grand format.'),
  P('p06', 's1', 'T-shirt brodé Kin', 'homme', 'tshirt', '#1f3fd6', false, 15, V(['M', 'L', 'XL'], 'Bleu', [7, 8, 4]), 'Coton épais, broderie « Kin » sur le cœur.'),
  P('p23', 's1', 'Escarpins vernis', 'chaussures', 'chaussure', '#d02b4a', false, 48, V(['37', '38', '39'], 'Rouge', [2, 2, 1]), 'Talon 8 cm, cuir verni.'),
  P('p07', 's2', 'Ensemble pagne trois pièces', 'femme', 'robe', '#ffb000', true, 55, V(['M', 'L'], 'Jaune', [1, 2]), 'Haut, jupe et foulard assortis, cousus à l’atelier.'),
  P('p08', 's2', 'Chemise wax manches courtes', 'homme', 'chemise', '#0e7c86', true, 30, V(['M', 'L', 'XL'], 'Bleu canard', [2, 3, 2]), 'Coupe droite, wax 100 % coton.'),
  P('p09', 's2', 'Pagne Super wax 6 yards', 'pagne', 'pagne', '#c81d25', true, 35, V(['6 yards'], 'Rouge', [6]), 'Coupon de 6 yards, motif bulles.'),
  P('p10', 's2', 'Robe enfant wax', 'enfant', 'robe', '#7a3cc8', true, 18, V(['4 ans', '6 ans'], 'Violet', [3, 3]), 'Robe à volants pour fillette.'),
  P('p11', 's3', 'Costume trois pièces', 'homme', 'costume', '#2c3170', false, 180, V(['48', '50', '52'], 'Bleu nuit', [1, 2, 1]), 'Laine froide, gilet assorti, revers en pointe.'),
  P('p12', 's3', 'Chemise popeline', 'homme', 'chemise', '#f2c6d3', false, 40, V(['39', '40', '41', '42'], 'Rose', [3, 4, 2, 2]), 'Popeline de coton, col italien.'),
  P('p13', 's3', 'Mocassins cuir', 'chaussures', 'chaussure', '#5a2e1a', false, 120, V(['41', '42', '43', '44'], 'Marron', [2, 2, 2, 1]), 'Cuir patiné à la main, semelle cousue.'),
  P('p14', 's3', 'Pantalon à pinces', 'homme', 'pantalon', '#c9b79c', false, 55, V(['40', '42', '44'], 'Beige', [3, 2, 2]), 'Taille haute, double pince.'),
  P('p15', 's3', 'Veste croisée rouge', 'homme', 'costume', '#b3122e', false, 150, V(['48', '50'], 'Rouge', [1, 2]), 'Veste six boutons pour les grandes occasions.'),
  P('p16', 's4', 'Jean droit brut', 'homme', 'pantalon', '#24365e', false, 22, V(['30', '32', '34', '36'], 'Brut', [20, 20, 20, 15]), 'Denim 14 oz, coupe droite.', { gros: { min: 10, price: 16 } }),
  P('p17', 's4', 'T-shirt coton uni', 'homme', 'tshirt', '#f4f4f2', false, 6, V(['S', 'M', 'L', 'XL'], 'Blanc', [60, 56, 40, 40]), 'Coton 160 g, col rond.', { gros: { min: 24, price: 4 } }),
  P('p18', 's4', 'Baskets toile', 'chaussures', 'chaussure', '#2b2b2b', false, 25, V(['39', '40', '41', '42', '43'], 'Noir', [10, 11, 13, 12, 8]), 'Toile robuste, semelle caoutchouc.', { gros: { min: 6, price: 19 } }),
  P('p19', 's4', 'Robe d’été fluide', 'femme', 'robe', '#ef7d9b', false, 19, V(['S', 'M', 'L'], 'Rose', [15, 18, 10]), 'Viscose légère, bretelles fines.', { gros: { min: 12, price: 13 } }),
  P('p20', 's4', 'Jupe plissée', 'femme', 'jupe', '#d9a21b', false, 17, V(['S', 'M', 'L'], 'Moutarde', [10, 14, 8]), 'Plissé soleil, taille élastique.', { gros: { min: 12, price: 12 } }),
  P('p21', 's5', 'Salopette enfant', 'enfant', 'pantalon', '#4a8fe0', false, 16, V(['2 ans', '4 ans'], 'Bleu', [5, 5]), 'Denim doux, bretelles réglables.'),
  P('p22', 's5', 'T-shirt enfant', 'enfant', 'tshirt', '#ffc21a', false, 7, V(['4 ans', '6 ans', '8 ans'], 'Jaune', [8, 8, 6]), 'Coton bio.'),
  P('p24', 's8', 'Chemise wax col officier', 'homme', 'chemise', '#0b6e4f', true, 34, V(['M', 'L', 'XL'], 'Vert', [3, 4, 2]), 'Wax hollandais, col officier, coupe ajustée.'),
  P('p25', 's8', 'Pantalon chino', 'homme', 'pantalon', '#b08d57', false, 29, V(['40', '42', '44'], 'Sable', [4, 3, 2]), 'Coton sergé, coupe droite, ceinture à passants.'),
  P('p26', 's8', 'Polo piqué', 'homme', 'tshirt', '#1d3557', false, 18, V(['M', 'L', 'XL'], 'Marine', [6, 5, 3]), 'Maille piquée, col trois boutons.'),
  P('p27', 's10', 'Costume trois pièces sur mesure', 'homme', 'costume', '#3b2a5a', false, 240, V(['Sur mesure'], 'Aubergine', [3]), 'Deux essayages, livré en trois semaines.'),
  P('p29', 's4', 'Pagne Super wax 6 yards', 'pagne', 'pagne', '#1d4ed8', true, 31, V(['6 yards'], 'Bleu roi', [9]), 'Coupon de 6 yards, prix de dépôt.'),
  P('p30', 's1', 'Pagne Super wax 6 yards', 'pagne', 'pagne', '#0b6e4f', true, 38, V(['6 yards'], 'Vert', [4]), 'Coupon de 6 yards, motif éventail.'),
  P('p28', 's10', 'Gilet brodé', 'homme', 'costume', '#7a1f3d', false, 70, V(['48', '50', '52'], 'Bordeaux', [2, 2, 1]), 'Broderie dorée faite à la main, dos satiné.'),
  // dépôt Sapologie : stock central, pas publié sur le Market
  P('p41', 's11', 'Costume trois pièces', 'homme', 'costume', '#2c3170', false, 180, V(['48', '50', '52'], 'Bleu nuit', [6, 6, 5]), 'Laine froide, gilet assorti, revers en pointe.', { published: false }),
  P('p42', 's11', 'Chemise popeline', 'homme', 'chemise', '#f2c6d3', false, 40, V(['39', '40', '41', '42'], 'Rose', [10, 8, 10, 8]), 'Popeline de coton, col italien.', { published: false }),
  P('p43', 's11', 'Pantalon à pinces', 'homme', 'pantalon', '#c9b79c', false, 55, V(['40', '42', '44'], 'Beige', [8, 6, 6]), 'Taille haute, double pince.', { published: false }),
  P('p44', 's11', 'Mocassins cuir', 'chaussures', 'chaussure', '#5a2e1a', false, 120, V(['41', '42', '43', '44'], 'Marron', [4, 3, 5, 3]), 'Cuir patiné à la main, semelle cousue.', { published: false })
];


const R2 = x => Math.round(x * 100) / 100;
const HV = (s, c, p, k, q) => ({ s, c, p, k, q });
const H = (id, shopId, name, cat, kind, color, unit, ref, variants, desc, extra = {}) => ({ id, shopId, name, cat, kind, color, wax: false, unit, ref, price: Math.min(...variants.map(v => v.p)), variants, desc, published: true, created: t(60 - Number(id.slice(1))), ...extra });
products.push(
  H('h01', 's6', 'Ciment gris CPJ 42,5', 'materiaux', 'ciment', '#9ca3af', 'sac', 'CIM-425', [HV('50 kg', 'Gris', 11, 8.6, 95)], 'Ciment Portland pour béton armé, dalles et fondations.', { min: 30, loc: 'Dépôt, allée A', weight: 50, supplierId: 'f1', gros: { min: 20, pct: 6 } }),
  H('h02', 's6', 'Fer à béton HA 12 m', 'materiaux', 'barre', '#7c5a43', 'barre', 'FER-HA', [HV('Ø8', 'Acier HA', 5.5, 4.2, 150), HV('Ø10', 'Acier HA', 8, 6.1, 120), HV('Ø12', 'Acier HA', 11.5, 8.9, 90)], 'Barres à haute adhérence de 12 m pour béton armé.', { min: 40, loc: 'Cour, râtelier 1', weight: 7, supplierId: 'f1', gros: { min: 50, pct: 8 } }),
  H('h03', 's6', 'Tôle ondulée galvanisée', 'materiaux', 'tole', '#94a3b8', 'tôle', 'TOL-BG32', [HV('2 m · BG32', 'Galvanisé', 7.5, 5.6, 80), HV('3 m · BG32', 'Galvanisé', 11, 8.3, 60)], 'Tôle de toiture ondulée, épaisseur BG32.', { min: 20, loc: 'Cour, pile 2', weight: 9, supplierId: 'f1', gros: { min: 30, pct: 6 } }),
  H('h04', 's6', 'Peinture acrylique murale', 'peinture', 'peinture', '#38bdf8', 'seau', 'PEI-ACR', [HV('4 L', 'Blanc', 14, 10, 25), HV('20 L', 'Blanc', 55, 41, 2), HV('4 L', 'Bleu ciel', 15, 10.8, 10)], 'Peinture à l’eau lessivable pour murs intérieurs et extérieurs.', { min: 4, loc: 'Rayon C2', weight: 6, supplierId: 'f2' }),
  H('h05', 's6', 'Câble électrique rigide H07V-U', 'electricite', 'cable', '#dc2626', 'rouleau', 'CAB-H07', [HV('1,5 mm² · 100 m', 'Rouge', 38, 28, 14), HV('2,5 mm² · 100 m', 'Bleu', 55, 41, 3)], 'Câble cuivre rigide pour installations domestiques.', { min: 5, loc: 'Rayon E1', weight: 2, supplierId: 'f3' }),
  H('h06', 's6', 'Tuyau PVC pression 4 m', 'plomberie', 'tuyau', '#a8a29e', 'barre', 'PVC-PR', [HV('Ø32', 'Gris', 4, 2.8, 60), HV('Ø50', 'Gris', 6.5, 4.6, 40), HV('Ø110', 'Gris', 12, 8.7, 25)], 'Tuyau PVC pression pour l’adduction d’eau.', { min: 15, loc: 'Cour, râtelier 2', weight: 3, supplierId: 'f3' }),
  H('h07', 's6', 'Marteau de coffreur 600 g', 'outillage', 'marteau', '#4b5563', 'pièce', 'OUT-MRT', [HV('600 g', 'Manche bois', 9, 5.5, 18)], 'Tête forgée, manche en bois dur.', { min: 5, loc: 'Rayon O1', weight: 0.8, supplierId: 'f3' }),
  H('h08', 's6', 'Perceuse à percussion 750 W', 'outillage', 'perceuse', '#f59e0b', 'pièce', 'OUT-PRC', [HV('750 W', 'Avec coffret', 68, 49, 2)], 'Mandrin 13 mm, vitesse variable, livrée avec coffret.', { min: 3, loc: 'Vitrine', weight: 2.5, supplierId: 'f3' }),
  H('h09', 's6', 'Vis à bois tête fraisée', 'visserie', 'vis', '#a8a29e', 'boîte', 'VIS-BOI', [HV('4×40 · boîte de 200', 'Zingué', 4.5, 2.6, 48), HV('5×60 · boîte de 100', 'Zingué', 5, 2.9, 40)], 'Vis zinguées pour menuiserie et coffrage.', { min: 10, loc: 'Rayon V3', weight: 0.6, supplierId: 'f3' }),
  H('h10', 's6', 'Cadenas laiton 50 mm', 'visserie', 'cadenas', '#ca8a04', 'pièce', 'SER-CAD', [HV('50 mm', '3 clés', 6, 3.6, 29)], 'Corps en laiton massif, anse en acier trempé.', { min: 8, loc: 'Vitrine', weight: 0.4, supplierId: 'f3' }),
  H('h11', 's7', 'Ciment gris CPJ 42,5', 'materiaux', 'ciment', '#9ca3af', 'sac', 'CIM-425', [HV('50 kg', 'Gris', 10.5, 8.4, 290)], 'Livraison sur chantier possible dès 20 sacs.', { min: 50, loc: 'Dépôt', weight: 50, gros: { min: 50, pct: 5 } }),
  H('h12', 's7', 'Brouette renforcée 90 L', 'outillage', 'brouette', '#1d4ed8', 'pièce', 'CHA-BRT', [HV('90 L', 'Roue gonflable', 48, 34, 7)], 'Cuve en acier, châssis tubulaire, roue gonflable.', { min: 3, loc: 'Cour', weight: 18 }),
  H('h13', 's7', 'Pointes tête plate', 'visserie', 'vis', '#78716c', 'kg', 'CLO-PT', [HV('70 mm', 'Acier', 2.5, 1.6, 100), HV('100 mm', 'Acier', 2.6, 1.7, 80)], 'Pointes pour coffrage et charpente, vendues au kilo.', { min: 20, loc: 'Rayon 2', weight: 1 }),
  H('h15', 's9', 'Ciment gris CPJ 42,5', 'materiaux', 'ciment', '#9ca3af', 'sac', 'CIM-425', [HV('50 kg', 'Gris', 11.5, 9, 60)], 'Sac de 50 kg, livraison à Ngaliema dès 10 sacs.', { min: 20, loc: 'Dépôt', weight: 50, gros: { min: 30, pct: 5 } }),
  H('h16', 's9', 'Peinture glycéro brillante', 'peinture', 'peinture', '#f8fafc', 'boîte', 'PEI-GLY', [HV('1 L', 'Blanc', 9, 6.2, 12), HV('4 L', 'Blanc', 30, 22, 5)], 'Peinture à l’huile pour portes, fenêtres et grilles.', { min: 4, loc: 'Rayon 1', weight: 4.5 }),
  H('h17', 's9', 'Tuyau PVC évacuation 4 m', 'plomberie', 'tuyau', '#a8a29e', 'barre', 'PVC-EV', [HV('Ø75', 'Gris', 7, 4.9, 20), HV('Ø110', 'Gris', 11, 7.8, 14)], 'Pour les eaux usées et les gouttières.', { min: 8, loc: 'Cour', weight: 4 }),
  H('h14', 's7', 'Casque de chantier', 'securite', 'casque', '#facc15', 'pièce', 'EPI-CAS', [HV('Taille unique', 'Jaune', 7, 4.2, 23)], 'Casque ABS avec harnais réglable.', { min: 5, loc: 'Rayon 3', weight: 0.4 })
);
const suppliers = [
  { id: 'f1', shopId: 's6', name: 'Dépôt Matériaux Kingabwa', phone: '+243 81 555 0611', commune: 'Limete', delay: 2 },
  { id: 'f2', shopId: 's6', name: 'Grossiste Peintures Gombe', phone: '+243 82 555 0612', commune: 'Gombe', delay: 3 },
  { id: 'f3', shopId: 's6', name: 'Import Outillage Matonge', phone: '+243 99 555 0613', commune: 'Kalamu', delay: 5 }
];
const BL = (pid, vi, q, k) => { const p = products.find(x => x.id === pid), v = p.variants[vi]; return { pid, vi, name: p.name, spec: v.s + (v.c && v.c !== '—' ? ' · ' + v.c : ''), s: v.s, c: v.c, q, k }; };
const achats = [
  { id: 'b1', shopId: 's6', supplierId: 'f1', num: 'BC-2041', created: t(15), status: 'recu', receivedAt: t(13), lines: [BL('h01', 0, 100, 8.6), BL('h02', 1, 80, 6.1)] },
  { id: 'b2', shopId: 's6', supplierId: 'f2', num: 'BC-2042', created: t(2), status: 'envoye', lines: [BL('h04', 1, 10, 41)] }
];
achats.forEach(b => b.total = R2(b.lines.reduce((a, l) => a + l.q * l.k, 0)));
const DL = (pid, vi, q, u) => { const p = products.find(x => x.id === pid), v = p.variants[vi]; return { pid, vi, name: p.name, spec: v.s + (v.c && v.c !== '—' ? ' · ' + v.c : ''), unit: p.unit, q, u }; };
const devis = [
  { id: 'q1', shopId: 's6', num: 'DV-0318', created: t(3), validUntil: t(-12), client: 'Entreprise BTP Lukusa', phone: '+243 81 555 1601', site: 'Villa R+1, Mont-Ngafula', remise: 5, status: 'en_attente', lines: [DL('h01', 0, 120, 10.34), DL('h02', 1, 60, 7.36), DL('h02', 2, 40, 11.5), DL('h03', 1, 45, 10.34)] },
  { id: 'q2', shopId: 's6', num: 'DV-0311', created: t(12), validUntil: t(-3), client: 'M. Kalala', phone: '+243 99 555 1602', site: 'Rénovation du salon, Limete', remise: 0, status: 'accepte', lines: [DL('h04', 0, 6, 14), DL('h07', 0, 1, 9)] }
];
devis.forEach(d => { d.sub = R2(d.lines.reduce((a, l) => a + l.q * l.u, 0)); d.total = R2(d.sub * (1 - d.remise / 100)); });

const I = (pid, s, c, q, u) => { const p = products.find(x => x.id === pid); return { pid, name: p.name, s, c, q, u }; };
const tot = items => Math.round(items.reduce((a, i) => a + i.q * i.u, 0) * 100) / 100;
const r2 = x => Math.round(x * 100) / 100;
let n = 1000;
const O = (id, shopId, days, status, pay, op, customer, items, rate) => {
  const total = tot(items);
  const created = t(days, -2);
  const flow = ['nouvelle', 'confirmee', 'expediee', 'livree'];
  const hist = [];
  if (status === 'annulee') hist.push({ s: 'nouvelle', t: created }, { s: 'annulee', t: created + 5 * 3600000 });
  else flow.slice(0, flow.indexOf(status) + 1).forEach((s, i) => hist.push({ s, t: created + i * 10 * 3600000 }));
  return { id, num: 'BNB-' + (++n), shopId, created, status, pay, op, customer, items, total, rate, paid: pay === 'mobile', commission: status === 'livree' ? r2(total * rate / 100) : null, hist };
};
const orders = [
  O('o01', 's1', 12, 'livree', 'livraison', '', { name: 'Grâce M.', phone: '+243 81 555 1201', commune: 'Ngaliema', addr: 'Av. des Cliniques 14' }, [I('p01', 'M', 'Rouge', 1, 45), I('p05', 'Unique', 'Cognac', 1, 38)], 8),
  O('o02', 's3', 10, 'livree', 'mobile', 'M-Pesa', { name: 'Patrick K.', phone: '+243 81 555 1202', commune: 'Gombe', addr: 'Bd du 30 Juin 220' }, [I('p11', '50', 'Bleu nuit', 1, 180)], 6),
  O('o03', 's4', 9, 'livree', 'retrait', '', { name: 'Boutique Chez Mado', phone: '+243 82 555 1203', commune: 'Masina', addr: '' }, [I('p17', 'M', 'Blanc', 24, 4), I('p16', '32', 'Brut', 10, 16)], 8),
  O('o04', 's2', 8, 'livree', 'livraison', '', { name: 'Ruth B.', phone: '+243 85 555 1204', commune: 'Lemba', addr: 'Av. Kikwit 9' }, [I('p08', 'L', 'Bleu canard', 1, 30)], 10),
  O('o05', 's1', 6, 'livree', 'mobile', 'Orange Money', { name: 'Daniel N.', phone: '+243 89 555 1205', commune: 'Limete', addr: '7e rue, n° 32' }, [I('p06', 'L', 'Bleu', 2, 15), I('p02', 'M', 'Écru', 1, 32)], 8),
  O('o10', 's3', 5, 'annulee', 'livraison', '', { name: 'Fabrice O.', phone: '+243 97 555 1210', commune: 'Bandalungwa', addr: 'Av. Kasaï 3' }, [I('p12', '40', 'Rose', 1, 40)], 6),
  O('o06', 's3', 3, 'expediee', 'livraison', '', { name: 'Junior M.', phone: '+243 99 555 1206', commune: 'Kintambo', addr: 'Av. Nguma 51' }, [I('p13', '42', 'Marron', 1, 120)], 6),
  O('o07', 's1', 2, 'confirmee', 'retrait', '', { name: 'Sarah L.', phone: '+243 81 555 1207', commune: 'Gombe', addr: '' }, [I('p04', 'S', 'Prune', 1, 65)], 8),
  O('o08', 's4', 1, 'nouvelle', 'livraison', '', { name: 'Esther K.', phone: '+243 82 555 1208', commune: 'Ndjili', addr: 'Quartier 7, av. Kimwenza 18' }, [I('p19', 'M', 'Rose', 2, 19), I('p18', '40', 'Noir', 1, 25)], 8),
  O('o09', 's2', 0.3, 'nouvelle', 'mobile', 'Airtel Money', { name: 'Nadine T.', phone: '+243 97 555 1209', commune: 'Kalamu', addr: 'Av. Victoire 112' }, [I('p07', 'M', 'Jaune', 1, 55)], 10),
  O('o11', 's1', 0.1, 'nouvelle', 'livraison', '', { name: 'Merveille K.', phone: '+243 84 555 1211', commune: 'Kalamu', addr: 'Av. de l’Université 40' }, [I('p23', '38', 'Rouge', 1, 48)], 8),
  O('o12', 's6', 7, 'livree', 'mobile', 'M-Pesa', { name: 'Chantier Ngaliema (M. Tshala)', phone: '+243 81 555 1212', commune: 'Ngaliema', addr: 'Av. Pumbu 8' }, [I('h01', '50 kg', 'Gris', 25, 10.34)], 8),
  O('o14', 's7', 5, 'livree', 'livraison', '', { name: 'Mme Bokele', phone: '+243 85 555 1214', commune: 'Kimbanseke', addr: 'Quartier Mokali 22' }, [I('h12', '90 L', 'Roue gonflable', 1, 48), I('h14', 'Taille unique', 'Jaune', 2, 7)], 10),
  O('o13', 's6', 0.5, 'nouvelle', 'livraison', '', { name: 'Papy N.', phone: '+243 84 555 1213', commune: 'Limete', addr: '10e rue, n° 14' }, [I('h03', '3 m · BG32', 'Galvanisé', 12, 11), I('h09', '4×40 · boîte de 200', 'Zingué', 2, 4.5)], 8)
];

const Sx = (id, shopId, days, pay, items, client = '') => ({ id, shopId, created: t(days, -4), pay, items, total: tot(items), client });
const sales = [
  Sx('v01', 's1', 13, 'especes', [I('p06', 'M', 'Bleu', 1, 15)]),
  Sx('v02', 's1', 9, 'mobile', [I('p02', 'L', 'Écru', 1, 32)]),
  Sx('v03', 's1', 4, 'especes', [I('p03', 'S', 'Noir', 1, 28)]),
  Sx('v04', 's1', 1, 'especes', [I('p01', 'S', 'Rouge', 1, 45), I('p05', 'Unique', 'Cognac', 1, 38)], 'Mme Kabongo'),
  Sx('v05', 's1', 0.2, 'mobile', [I('p06', 'XL', 'Bleu', 2, 15)]),
  Sx('v06', 's2', 7, 'especes', [I('p09', '6 yards', 'Rouge', 1, 35)]),
  Sx('v07', 's2', 2, 'mobile', [I('p08', 'M', 'Bleu canard', 1, 30)]),
  Sx('v08', 's3', 6, 'carte', [I('p12', '41', 'Rose', 2, 40)]),
  Sx('v09', 's3', 3, 'especes', [I('p14', '42', 'Beige', 1, 55)]),
  Sx('v10', 's3', 1, 'carte', [I('p11', '48', 'Bleu nuit', 1, 180)], 'M. Lokwa'),
  Sx('v11', 's4', 10, 'especes', [I('p17', 'L', 'Blanc', 30, 4)], 'Dépôt Masina'),
  Sx('v12', 's4', 5, 'mobile', [I('p16', '34', 'Brut', 5, 22)]),
  Sx('v13', 's4', 2, 'especes', [I('p18', '41', 'Noir', 2, 25)]),
  Sx('v14', 's6', 4, 'especes', [I('h07', '600 g', 'Manche bois', 2, 9), I('h10', '50 mm', '3 clés', 1, 6)], 'Menuiserie Nsimba'),
  Sx('v15', 's6', 1, 'mobile', [I('h05', '1,5 mm² · 100 m', 'Rouge', 1, 38)]),
  Sx('v16', 's7', 2, 'especes', [I('h11', '50 kg', 'Gris', 10, 10.5)]),
  Sx('v17', 's8', 1, 'mobile', [I('p26', 'L', 'Marine', 2, 18)]),
  Sx('v18', 's9', 3, 'especes', [I('h15', '50 kg', 'Gris', 10, 11.5)], 'Chantier Binza'),
  Sx('v19', 's10', 2, 'carte', [I('p28', '50', 'Bordeaux', 1, 70)], 'M. Mpia')
];

const W = (id, shopId, days, type, label, amount, ref = '') => ({ id, shopId, created: t(days), type, label, amount: r2(amount), ref });
const com = id => orders.find(o => o.id === id);
const wallet = [
  W('w01', 's1', 30, 'recharge', 'Recharge M-Pesa', 50),
  W('w02', 's1', 5, 'abonnement', 'Abonnement Pro (30 jours)', -25),
  W('w03', 's1', 11, 'commission', 'Commission 8 % · ' + com('o01').num, -com('o01').commission, 'o01'),
  W('w04', 's1', 5.5, 'reversement', 'Reversement Mobile Money · ' + com('o05').num, com('o05').total - com('o05').commission, 'o05'),
  W('w05', 's2', 35, 'recharge', 'Recharge Airtel Money', 20),
  W('w06', 's2', 33, 'abonnement', 'Abonnement Essentiel (30 jours)', -10),
  W('w07', 's2', 7, 'commission', 'Commission 10 % · ' + com('o04').num, -com('o04').commission, 'o04'),
  W('w08', 's3', 40, 'recharge', 'Recharge M-Pesa', 100),
  W('w09', 's3', 2, 'abonnement', 'Abonnement Entreprise (30 jours)', -60),
  W('w10', 's3', 9, 'reversement', 'Reversement Mobile Money · ' + com('o02').num, com('o02').total - com('o02').commission, 'o02'),
  W('w11', 's4', 20, 'recharge', 'Recharge Orange Money', 60),
  W('w12', 's4', 1, 'abonnement', 'Abonnement Pro (30 jours)', -25),
  W('w13', 's4', 8, 'commission', 'Commission 8 % · ' + com('o03').num, -com('o03').commission, 'o03'),
  W('w14', 's6', 30, 'recharge', 'Recharge M-Pesa', 80),
  W('w15', 's6', 10, 'abonnement', 'Abonnement Pro (30 jours)', -25),
  W('w16', 's6', 6.5, 'reversement', 'Séquestre libéré · ' + com('o12').num, com('o12').total - com('o12').commission, 'o12'),
  W('w17', 's7', 25, 'recharge', 'Recharge Airtel Money', 30),
  W('w18', 's7', 18, 'abonnement', 'Abonnement Essentiel (30 jours)', -10),
  W('w19', 's7', 4.5, 'commission', 'Commission 10 % · ' + com('o14').num, -com('o14').commission, 'o14'),
  W('w20', 's8', 48, 'recharge', 'Recharge M-Pesa', 40),
  W('w21', 's9', 28, 'recharge', 'Recharge Orange Money', 60),
  W('w22', 's10', 44, 'recharge', 'Recharge M-Pesa', 50)
];

const T = (id, shopId, name, role, phone) => ({ id, shopId, name, role, phone });
const team = [
  T('t01', 's1', 'Chantal M.', 'proprietaire', '+243 81 555 0101'),
  T('t02', 's1', 'Bijou N.', 'gerant', '+243 81 555 0111'),
  T('t03', 's1', 'Joël K.', 'caissier', '+243 81 555 0112'),
  T('t04', 's2', 'Mama Josée', 'proprietaire', '+243 82 555 0202'),
  T('t05', 's3', 'Hervé S.', 'proprietaire', '+243 99 555 0303'),
  T('t06', 's3', 'Cédric B.', 'gerant', '+243 99 555 0313'),
  T('t07', 's3', 'Aline T.', 'caissier', '+243 99 555 0314'),
  T('t08', 's4', 'Papa Didier', 'proprietaire', '+243 84 555 0404'),
  T('t09', 's4', 'Rachel M.', 'caissier', '+243 84 555 0414'),
  T('t10', 's5', 'Béatrice L.', 'proprietaire', '+243 85 555 0505'),
  T('t11', 's6', 'Jean-Pierre T.', 'proprietaire', '+243 81 555 0606'),
  T('t12', 's6', 'Arsène K.', 'gerant', '+243 81 555 0616'),
  T('t13', 's7', 'Maman Thérèse', 'proprietaire', '+243 85 555 0707'),
  T('t14', 's8', 'Chantal M.', 'proprietaire', '+243 81 555 0101'),
  T('t15', 's8', 'Fabrice E.', 'gerant', '+243 81 555 0818'),
  T('t16', 's9', 'Chantal M.', 'proprietaire', '+243 81 555 0101'),
  T('t17', 's9', 'Patrick L.', 'gerant', '+243 81 555 0919'),
  T('t18', 's10', 'Hervé S.', 'proprietaire', '+243 99 555 0303'),
  T('t19', 's10', 'Mamie K.', 'caissier', '+243 99 555 1011'),
  T('t20', 's11', 'Hervé S.', 'proprietaire', '+243 99 555 0303'),
  T('t21', 's11', 'Cédric B.', 'gerant', '+243 99 555 0313')
];

const measures = [
  { id: 'm01', shopId: 's2', client: 'Ruth B.', phone: '+243 85 555 1204', garment: 'Robe de cérémonie en wax', m: { poitrine: 92, taille: 74, hanches: 102, epaules: 38, longueur: 120, manche: 0 }, price: 60, deposit: 30, due: t(-4), status: 'confection', created: t(6) },
  { id: 'm02', shopId: 's2', client: 'Prisca M.', phone: '+243 82 555 1302', garment: 'Ensemble jupe et haut', m: { poitrine: 88, taille: 70, hanches: 98, epaules: 37, longueur: 95, manche: 25 }, price: 45, deposit: 20, due: t(-9), status: 'mesures', created: t(1) },
  { id: 'm03', shopId: 's2', client: 'Jean-Paul K.', phone: '+243 99 555 1303', garment: 'Chemise wax sur mesure', m: { poitrine: 104, taille: 92, hanches: 0, epaules: 46, longueur: 78, manche: 64 }, price: 35, deposit: 35, due: t(5), status: 'livree', created: t(14) }
];


const admins = [
  { id: 'a1', name: 'Direction BNB', role: 'super', phone: '+243 81 555 0900' },
  { id: 'a2', name: 'Nathalie B.', role: 'finance', phone: '+243 81 555 0901' },
  { id: 'a3', name: 'Christian M.', role: 'moderation', phone: '+243 82 555 0902' },
  { id: 'a4', name: 'Sandra K.', role: 'support', phone: '+243 99 555 0903' }
];
const disputes = [
  { id: 'd1', orderId: 'o06', num: 'BNB-1007', shopId: 's3', created: t(1, 3), reason: 'Colis non reçu', text: 'Le livreur devait passer hier, je n’ai toujours rien reçu.', name: 'Junior M.', phone: '+243 99 555 1206', status: 'ouvert' },
  { id: 'd2', orderId: 'o01', num: 'BNB-1001', shopId: 's1', created: t(10), reason: 'Article non conforme', text: 'La robe taille plus petit que la taille indiquée.', name: 'Grâce M.', phone: '+243 81 555 1201', status: 'resolu', resolution: 'rejete', note: 'Échange proposé par la boutique et accepté par la cliente.', closedAt: t(9), by: 'Sandra K. · Support client' },
  { id: 'd3', orderId: 'o05', num: 'BNB-1005', shopId: 's1', created: t(5), reason: 'Article endommagé', text: 'Les deux t-shirts ont déteint au premier lavage.', name: 'Daniel N.', phone: '+243 89 555 1205', status: 'resolu', resolution: 'rembourse', refund: 30, recovId: 'r1', note: 'BNB a remboursé le client ; récupération sur les prochaines ventes du t-shirt.', closedAt: t(4), by: 'Sandra K. · Support client' }
];
const A = (id, days, role, actor, action, target, detail = '') => ({ id, t: t(days), role, actor, action, target, detail });
const audit = [
  A('j1', 119, 'super', 'Direction BNB · Super-admin', 'Boutique validée', 'Maison Elamba', 'Documents complets'),
  A('j2', 94, 'super', 'Direction BNB · Super-admin', 'Boutique validée', 'Kin Wax Atelier', 'Documents complets'),
  A('j3', 79, 'moderation', 'Christian M. · Modération', 'Boutique validée', 'Sapologie Store', 'Documents complets'),
  A('j4', 59, 'moderation', 'Christian M. · Modération', 'Boutique validée', 'Dépôt Matonge Mode', 'Documents complets'),
  A('j5', 15, 'super', 'Direction BNB · Super-admin', 'Réglages modifiés', 'Plateforme', 'Commission Pro : 8 %'),
  A('j6', 9, 'support', 'Sandra K. · Support client', 'Litige traité', 'BNB-1001', 'Réclamation non retenue : échange accepté'),
  A('j7', 69, 'moderation', 'Christian M. · Modération', 'Boutique validée', 'Quincaillerie La Fondation', 'Documents complets'),
  A('j8', 39, 'moderation', 'Christian M. · Modération', 'Boutique validée', 'Ets Mbote Matériaux', 'Documents complets'),
  A('j10', 49, 'moderation', 'Christian M. · Modération', 'Boutique validée', 'Elamba Homme', 'Deuxième établissement du compte Groupe Elamba'),
  A('j11', 29, 'moderation', 'Christian M. · Modération', 'Boutique validée', 'Quincaillerie Elamba', 'Troisième établissement du compte Groupe Elamba'),
  A('j12', 44, 'moderation', 'Christian M. · Modération', 'Boutique validée', 'Sapologie Sur Mesure', 'Deuxième établissement du compte Sapologie Group'),
  A('j9', 4, 'support', 'Sandra K. · Support client', 'Litige traité', 'BNB-1005', 'Client remboursé par BNB : $30, récupération sur les ventes de T-shirt brodé Kin')
];
// transferts de stock entre le dépôt Sapologie et ses boutiques
const TL = (pid, s, c, q, qr) => { const p = products.find(x => x.id === pid); const l = { pid, vi: p.variants.findIndex(v => v.s === s), name: p.name, ref: '', kind: p.kind, s, c, v: { s, c }, q }; if (qr != null) l.qr = qr; return l; };
const transfers = [
  { id: 'tr1', accountId: 'c3', shopId: 's11', toShopId: 's3', num: 'TR-0001', lines: [TL('p42', '40', 'Rose', 4, 3), TL('p43', '42', 'Beige', 2, 2)], status: 'recu', note: '', created: t(6, 1), sentBy: 'Cédric B.', receivedAt: t(6, 4), receivedBy: 'Aline T.' },
  { id: 'tr2', accountId: 'c3', shopId: 's11', toShopId: 's3', num: 'TR-0002', lines: [TL('p41', '50', 'Bleu nuit', 2), TL('p44', '42', 'Marron', 2)], status: 'envoye', note: 'Pour la vitrine des fêtes.', created: t(0.2), sentBy: 'Cédric B.' }
];
// programme de fidélité du Groupe Elamba (1 point par dollar, 100 points = 5 $)
const LY = (phone, name, created, hist) => { const m = { id: 'ly_c1_' + phone.replace(/\D/g, '').slice(-9), acct: 'c1', phone, name, points: 0, earned: 0, spent: 0, visits: 0, created: t(created), hist: [] };
  hist.forEach(([d, g, u, ref, sid]) => { m.points += g - u; m.earned += g; m.spent += u; m.visits++; m.t = t(d); m.hist.unshift({ t: t(d), g, u, a: 0, ref, note: '', sid }); }); return m; };
const loyalty = [
  LY('+243 89 555 1205', 'Daniel N.', 70, [[60, 45, 0, 'Ticket 8K2Q1A', 's1'], [41, 65, 0, 'Ticket 3HD7PZ', 's8'], [22, 38, 100, 'Ticket 9TQ4LM', 's1'], [9, 52, 0, 'Ticket 1XA8RE', 's1']]),
  LY('+243 81 555 1201', 'Grâce M.', 55, [[50, 120, 0, 'Ticket 4FJ2KD', 's1'], [18, 90, 0, 'Ticket 7PL3QS', 's1'], [3, 32, 200, 'Ticket 2WM9ZT', 's8']]),
  LY('+243 85 555 1214', 'Mme Bokele', 35, [[30, 230, 0, 'Ticket 6BN1VC', 's9'], [12, 115, 0, 'Ticket 5GH7YU', 's9']]),
  LY('+243 97 555 1209', 'Nadine T.', 15, [[14, 28, 0, 'Ticket 0QW3ER', 's1']])
];
const recov = [
  { id: 'r1', shopId: 's1', disputeId: 'd3', orderId: 'o05', num: 'BNB-1005', created: t(4), refund: 30, comRefund: 2.4, amount: 27.6, recovered: 0, pids: ['p06'], items: ['T-shirt brodé Kin'], status: 'en_cours', steps: [] }
];

// Avis vérifiés : un avis par commande livrée.
const livT = id => { const o = orders.find(x => x.id === id); const h = (o.hist || []).find(x => x.s === 'livree'); return h ? h.t : o.created; };
const RV = (id, oid, stars, text, reply, extra = {}) => { const o = orders.find(x => x.id === oid), c = livT(oid) + Math.round(0.3 * D); return Object.assign({ id, shopId: o.shopId, orderId: oid, num: o.num, name: o.customer.name, stars, text, created: c, pids: o.items.map(i => i.pid) }, reply ? { reply, replyAt: c + Math.round(0.2 * D) } : {}, extra); };
const reviews = [
  RV('av1', 'o01', 4, 'Belle robe, bien finie, mais elle taille un peu petit. La boutique a accepté un échange de taille.', 'Merci Grâce ! Nous précisons maintenant sur la fiche que ce modèle taille petit.'),
  RV('av2', 'o02', 4, 'Costume de très bonne qualité. Livré avec un jour de retard, mais le livreur avait prévenu.'),
  RV('av3', 'o03', 5, 'Commande en gros bien emballée, quantités exactes, facture claire.', 'Merci pour votre confiance, à la prochaine commande !'),
  RV('av4', 'o04', 5, 'Vrai Super wax, couleurs magnifiques, conforme à la photo.'),
  RV('av5', 'o05', 2, 'Les t-shirts ont déteint au premier lavage. BNB m’a remboursé rapidement.', 'Nous sommes désolés. Le lot en cause a été retiré de la vente.'),
  RV('av6', 'o12', 5, '25 sacs livrés sur le chantier à l’heure, prix de gros appliqué sans discussion.'),
  RV('av7', 'o14', 4, 'Brouette solide. Il a fallu appeler pour confirmer l’heure de livraison.')
];
// Messages entre clients et boutiques.
const MIN = 60000;
const Mx = (id, shopId, phone, cname, pid, from, at, text, extra = {}) => Object.assign({ id, thread: 'th_' + shopId + '_' + phone.replace(/\D/g, '').slice(-9), shopId, pid, cname, cphone: phone, from, text, created: at, read: true }, from === 'shop' ? { readC: true } : {}, extra);
const msgs = [
  Mx('m01', 's2', '+243 81 555 1301', 'Aline K.', 'p09', 'client', t(1.3), 'Bonjour, le pagne Super wax 6 yards existe-t-il aussi en bleu ?'),
  Mx('m02', 's2', '+243 81 555 1301', 'Aline K.', 'p09', 'shop', t(1.3) + 12 * MIN, 'Bonjour Aline ! Oui, il nous reste 2 pièces en bleu roi. Je peux vous en réserver une jusqu’à demain midi.'),
  Mx('m03', 's2', '+243 81 555 1301', 'Aline K.', 'p09', 'client', t(1.3) + 20 * MIN, 'Parfait, je passe la commande sur BNB ce soir. Merci !'),
  Mx('m04', 's6', '+243 99 555 1602', 'M. Kalala', 'h01', 'client', t(0.9), 'Bonjour, livrez-vous 40 sacs de ciment à Mont-Ngafula ?'),
  Mx('m05', 's6', '+243 99 555 1602', 'M. Kalala', 'h01', 'shop', t(0.9) + 25 * MIN, 'Bonjour M. Kalala, oui, en camionnette. Pour 40 sacs, le prix de gros s’applique : 10,34 $ le sac.'),
  Mx('m06', 's6', '+243 99 555 1602', 'M. Kalala', 'h01', 'client', t(0.9) + 40 * MIN, 'Envoyez-moi votre numéro M-Pesa, je paie directement pour aller plus vite.'),
  Mx('m07', 's6', '+243 99 555 1602', 'M. Kalala', 'h01', 'shop', t(0.9) + 50 * MIN, 'Merci, mais réglez via Vippi sur BNB : votre argent reste protégé jusqu’à la livraison, et vous gardez le prix de gros.', { readC: false }),
  Mx('m08', 's3', '+243 81 555 1202', 'Patrick K.', 'p11', 'client', t(3.2), 'Le costume trois pièces peut-il être retouché aux manches ?'),
  Mx('m09', 's3', '+243 81 555 1202', 'Patrick K.', 'p11', 'shop', t(3.2) + 40 * MIN, 'Oui, la retouche est offerte en boutique à Kintambo. Comptez 48 heures.'),
  Mx('m10', 's1', '+243 81 555 1207', 'Sarah L.', 'p01', 'client', t(0.08), 'Bonjour, la robe portefeuille taille-t-elle grand ? Je fais habituellement du M.', { read: false }),
  Mx('m11', 's1', '+243 89 555 1205', 'Daniel N.', 'p06', 'client', livT('o05') + Math.round(0.25 * D), 'Bonjour, les deux t-shirts ont déteint au premier lavage. Que puis-je faire ?'),
  Mx('m12', 's1', '+243 89 555 1205', 'Daniel N.', 'p06', 'shop', livT('o05') + Math.round(0.25 * D) + 35 * MIN, 'Nous sommes désolés. Faites une réclamation depuis le suivi de commande : BNB vous remboursera et nous retirons ce lot de la vente.')
];
// Signalements de clients.
const reports = [
  { id: 'sg1', pid: 'p17', shopId: 's4', reason: 'Prix ou description trompeurs', text: 'Annoncé 100 % coton, l’étiquette indique 60 % polyester.', phone: '', created: t(0.6), status: 'ouvert' }
];


// Demandes de démo reçues depuis la page publique.
const demos = [
  { id: 'dm1', name: 'Mireille Tshibangu', email: 'mireille.t@exemple.cd', country: 'CD', phone: '+243 81 555 2301', type: 'detail', size: '1', plan: 'essentiel', created: t(0.15), status: 'nouvelle' },
  { id: 'dm2', name: 'Ets Kalonji & Fils', email: '', country: 'CD', phone: '+243 99 555 2302', type: 'quincaillerie', size: '2-3', plan: 'pro', created: t(1.4), status: 'contactee', updated: t(1.1) },
  { id: 'dm3', name: 'Patrick Bolamba', email: 'p.bolamba@exemple.com', country: 'CG', phone: '+242 06 555 2303', type: 'grossiste', size: '4-15', plan: 'entreprise', created: t(3.2), status: 'faite', updated: t(2) }
];
const AG = (id, name, phone, vehicle, commune, owner, accountId, shopId, online, by) => ({ id, name, phone, vehicle, commune, owner, accountId, shopId, status: 'actif', online, code: '1234', created: t(30), by });
const agents = [
  AG('ag1', 'Héritier Mbuyi', '+243 81 600 0101', 'moto', 'Gombe', 'bnb', '', '', true, 'BNB'),
  AG('ag2', 'Christelle Kanku', '+243 82 600 0102', 'moto', 'Limete', 'bnb', '', '', true, 'BNB'),
  AG('ag3', 'Patrick Ilunga', '+243 85 600 0103', 'velo', 'Kalamu', 'bnb', '', '', true, 'BNB'),
  AG('ag4', 'Jonathan Lukusa', '+243 89 600 0104', 'voiture', 'Ngaliema', 'bnb', '', '', false, 'BNB'),
  AG('ag5', 'Moïse Tshibangu', '+243 81 600 0105', 'moto', 'Gombe', 'acct', 'c1', 's1', true, 'Maison Elamba'),
  AG('ag6', 'Glody Mukendi', '+243 97 600 0106', 'moto', 'Kintambo', 'acct', 'c3', 's3', false, 'Sapologie Store')
];
// livraisons passées, validées par la double confirmation
const pastLiv = (oid, ag, name) => { const o = orders.find(x => x.id === oid); const h = o.hist; const tk = (h.find(x => x.s === 'expediee') || h[h.length - 1]).t, dv = h[h.length - 1].t; o.liv = { st: 'validee', agentId: ag, offeredAt: tk - 30 * MIN, acceptedAt: tk - 28 * MIN, takenAt: tk, rcvAt: dv - 2 * MIN, validatedAt: dv, tried: [ag], log: [{ t: tk - 30 * MIN, e: 'Proposée à ' + name }, { t: dv, e: 'Validée par ' + name + ' : transaction confirmée par BNB' }] }; };
pastLiv('o05', 'ag2', 'Christelle Kanku');
pastLiv('o12', 'ag4', 'Jonathan Lukusa');
pastLiv('o02', 'ag1', 'Héritier Mbuyi');
// commande payée en attente d'un livreur (démo : +243 89 555 1205)
{ const o = O('o15', 's1', 0, 'confirmee', 'mobile', 'M-Pesa', { name: 'Daniel N.', phone: '+243 89 555 1205', commune: 'Limete', addr: '7e rue, n° 32' }, [I('p01', 'M', 'Rouge', 1, 45)], 8);
  o.created = NOW - 40 * MIN; o.hist = [{ s: 'nouvelle', t: NOW - 40 * MIN }, { s: 'confirmee', t: NOW - 25 * MIN }];
  o.liv = { st: 'proposee', agentId: 'ag2', offeredAt: NOW - 10000, tried: ['ag2'], km: 1.6, log: [{ t: NOW - 10000, e: 'Proposée à Christelle Kanku (1,6 km du client)' }] };
  orders.push(o); }
const seed = { seedNow: NOW, transfers, loyalty, config, agents, demos, reviews, msgs, reports, accounts, shops, products, orders, sales, wallet, team, measures, admins, disputes, audit, suppliers, achats, devis, recov };
fs.writeFileSync(__dirname + '/seed.json', JSON.stringify(seed));
const bal = {};
wallet.forEach(w => bal[w.shopId] = r2((bal[w.shopId] || 0) + w.amount));
console.log('docs:', demos.length + reviews.length + msgs.length + reports.length + accounts.length + shops.length + products.length + orders.length + sales.length + wallet.length + team.length + measures.length + admins.length + disputes.length + audit.length + suppliers.length + achats.length + devis.length + recov.length + 1, 'soldes:', bal);
