// Add only approved Nivasa assets and facts. Paths are relative to index.html.
window.NIVASA = {
  heroVideo: 'assets/nivasa-hero.mp4',
  // Optional portrait film. Keep null until supplied.
  mobileVideo: null,
  // [{src: 'assets/nivasa-side.jpg', alt: 'Nivasa side view'}, ...]
  exterior: [],
  interior: [],
  // Provide all 36 images before enabling. Loaded only when 360° is opened.
  // Example: Array.from({length:36}, (_,i)=>`assets/turntable/nivasa-${String(i+1).padStart(3,'0')}.jpg`)
  turntable: [],
  dimensionsDrawing: null,
  dimensions: {length: null, width: null, height: null, wheelbase: null},
  // Same-origin Python backend by default. A different origin needs explicit CORS support.
  enquiryEndpoint: '/api/enquiries'
};
