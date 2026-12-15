// Configuration des comptes Antiscroll (Firebase).
// Ces valeurs sont publiques par conception : ce sont les règles Firestore qui protègent les données.
window.ANTISCROLL_CONFIG = {
  firebase: {
    apiKey: 'REMPLACER',
    authDomain: 'REMPLACER',
    projectId: 'REMPLACER',
    appId: 'REMPLACER'
  },
  // Seul ce compte (connecté avec Google) peut importer et publier des annales.
  admin: 'REMPLACER'
};
