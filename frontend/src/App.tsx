import { BrowserRouter, Route, Routes } from "react-router-dom";
import { Navbar } from "./components/layout/Navbar";
import { SignalsProvider } from "./context/SignalsContext";
import { Dashboard } from "./pages/Dashboard";
import { History } from "./pages/History";
import { Insights } from "./pages/Insights";
import { Markets } from "./pages/Markets";
import { MarketDetail } from "./pages/MarketDetail";

export function App() {
  return (
    <BrowserRouter>
      <SignalsProvider>
        <div className="min-h-screen bg-page">
          <Navbar />
          <main className="mx-auto max-w-[1440px] px-6 py-5">
            <Routes>
              <Route path="/" element={<Dashboard />} />
              <Route path="/markets" element={<Markets />} />
              <Route path="/markets/:id" element={<MarketDetail />} />
              <Route path="/history" element={<History />} />
              <Route path="/insights" element={<Insights />} />
            </Routes>
          </main>
        </div>
      </SignalsProvider>
    </BrowserRouter>
  );
}
