// Configuration des comptes Antiscroll (Firebase).
// Ces valeurs sont publiques par conception : ce sont les règles Firestore qui protègent les données.
window.ANTISCROLL_CONFIG = {
  firebase: {
    apiKey: 'AIzaSyCnJ8LksViSPMkIMEE6azNadTYqfiIP93c',
    authDomain: 'antiscroll-767a1.firebaseapp.com',
    projectId: 'antiscroll-767a1',
    storageBucket: 'antiscroll-767a1.firebasestorage.app',
    messagingSenderId: '266340848092',
    appId: '1:266340848092:web:a708ceefeb843c53b1ff19'
  },
  // Seul ce compte (connecté avec Google) peut importer et publier des annales.
  admin: 'martinhuaupro@gmail.com'
};
