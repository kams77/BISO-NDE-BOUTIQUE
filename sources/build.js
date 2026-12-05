// Injecte les données de démonstration dans la page (repli quand la base n'est pas disponible).
const fs = require('fs');
const seed = fs.readFileSync(__dirname + '/seed.json', 'utf8').replace(/</g, '\\u003c');
const src = fs.readFileSync(__dirname + '/src.html', 'utf8');
if (!src.includes('__SEED__')) throw new Error('placeholder manquant');
fs.writeFileSync(__dirname + '/index.html', src.replace('__SEED__', () => seed));
console.log('index.html', fs.statSync(__dirname + '/index.html').size, 'octets');
