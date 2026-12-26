// Next.js production scaffold: calls the same FastAPI backend (NEXT_PUBLIC_API_URL).
// v1 studio UI ships in ../frontend/index.html; migrate views here component-by-component.
export default function Page(){return <main style={{background:'#09090F',color:'#fff',minHeight:'100vh',padding:32}}>
<h1>NEXORA AI STUDIO</h1><p>Next.js scaffold — API base: {process.env.NEXT_PUBLIC_API_URL||'http://localhost:8000'}</p></main>}
