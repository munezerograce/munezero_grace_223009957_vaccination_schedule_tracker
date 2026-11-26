import Script from "next/script";

export const metadata = { title: "Vaccination Schedule Tracker",
  description: "Manage vaccination schedules, appointments and records." };

export default function Layout({ children }) {
  return <html lang="en"><head><link rel="stylesheet" href="/assets/tracker.css" /></head>
    <body>{children}<Script src="/assets/tracker.js" strategy="afterInteractive" /></body></html>;
}
