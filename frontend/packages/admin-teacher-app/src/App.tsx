import { lazy, Suspense } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { QueryClientProvider } from "@tanstack/react-query";
import { queryClient } from "./lib/queryClient";
import { LoginPage } from "./pages/LoginPage";
import { ProtectedRoute } from "./routes/ProtectedRoute";

// Each screen is its own chunk: a teacher who only takes attendance never
// downloads the charts, the reports or the fees screens.
const DashboardPage = lazy(() => import("./pages/DashboardPage").then((m) => ({ default: m.DashboardPage })));
const SetupPage = lazy(() => import("./pages/SetupPage").then((m) => ({ default: m.SetupPage })));
const StaffPage = lazy(() => import("./pages/StaffPage").then((m) => ({ default: m.StaffPage })));
const PupilsListPage = lazy(() => import("./pages/PupilsListPage").then((m) => ({ default: m.PupilsListPage })));
const PupilDetailPage = lazy(() => import("./pages/PupilDetailPage").then((m) => ({ default: m.PupilDetailPage })));
const AttendancePage = lazy(() => import("./pages/AttendancePage").then((m) => ({ default: m.AttendancePage })));
const FeesPage = lazy(() => import("./pages/FeesPage").then((m) => ({ default: m.FeesPage })));
const ReportsPage = lazy(() => import("./pages/ReportsPage").then((m) => ({ default: m.ReportsPage })));
const MarksPage = lazy(() => import("./pages/MarksPage").then((m) => ({ default: m.MarksPage })));
const ImportPage = lazy(() => import("./pages/ImportPage").then((m) => ({ default: m.ImportPage })));
const MessagesPage = lazy(() => import("./pages/MessagesPage").then((m) => ({ default: m.MessagesPage })));
const ReportCardsPage = lazy(() => import("./pages/ReportCardsPage").then((m) => ({ default: m.ReportCardsPage })));
const WelfarePage = lazy(() => import("./pages/WelfarePage").then((m) => ({ default: m.WelfarePage })));
const DocumentsPage = lazy(() => import("./pages/DocumentsPage").then((m) => ({ default: m.DocumentsPage })));
const BrandingPage = lazy(() => import("./pages/BrandingPage").then((m) => ({ default: m.BrandingPage })));
const AnalysisPage = lazy(() => import("./pages/AnalysisPage").then((m) => ({ default: m.AnalysisPage })));
const RemarksPage = lazy(() => import("./pages/RemarksPage").then((m) => ({ default: m.RemarksPage })));
const AnnualPage = lazy(() => import("./pages/AnnualPage").then((m) => ({ default: m.AnnualPage })));
const ExamsPage = lazy(() => import("./pages/ExamsPage").then((m) => ({ default: m.ExamsPage })));
const GradingPage = lazy(() => import("./pages/GradingPage").then((m) => ({ default: m.GradingPage })));
const ModulesPage = lazy(() => import("./pages/ModulesPage").then((m) => ({ default: m.ModulesPage })));
const TransportPage = lazy(() => import("./pages/TransportPage").then((m) => ({ default: m.TransportPage })));
const LibraryPage = lazy(() => import("./pages/LibraryPage").then((m) => ({ default: m.LibraryPage })));
const InventoryPage = lazy(() => import("./pages/InventoryPage").then((m) => ({ default: m.InventoryPage })));
const TeachingPage = lazy(() => import("./pages/TeachingPage").then((m) => ({ default: m.TeachingPage })));
const MyClassesPage = lazy(() => import("./pages/MyClassesPage").then((m) => ({ default: m.MyClassesPage })));
const AdmissionsPage = lazy(() => import("./pages/AdmissionsPage").then((m) => ({ default: m.AdmissionsPage })));
const ParentRequestsPage = lazy(() => import("./pages/ParentRequestsPage").then((m) => ({ default: m.ParentRequestsPage })));
const FinancePage = lazy(() => import("./pages/FinancePage").then((m) => ({ default: m.FinancePage })));
const TimetablePage = lazy(() => import("./pages/TimetablePage").then((m) => ({ default: m.TimetablePage })));

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Suspense fallback={<div className="p-8 font-body text-sm text-ink/70" role="status">Loading…</div>}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route element={<ProtectedRoute />}>
            <Route path="/" element={<DashboardPage />} />
            <Route path="/setup" element={<SetupPage />} />
            <Route path="/staff" element={<StaffPage />} />
            <Route path="/teaching" element={<TeachingPage />} />
            <Route path="/my-classes" element={<MyClassesPage />} />
            <Route path="/attendance" element={<AttendancePage />} />
            <Route path="/parent-requests" element={<ParentRequestsPage />} />
            <Route path="/finance" element={<FinancePage />} />
            <Route path="/admissions" element={<AdmissionsPage />} />
            <Route path="/fees" element={<FeesPage />} />
            <Route path="/reports" element={<ReportsPage />} />
            <Route path="/marks" element={<MarksPage />} />
            <Route path="/import" element={<ImportPage />} />
            <Route path="/messages" element={<MessagesPage />} />
            <Route path="/report-cards" element={<ReportCardsPage />} />
            <Route path="/welfare" element={<WelfarePage />} />
            <Route path="/documents" element={<DocumentsPage />} />
            <Route path="/branding" element={<BrandingPage />} />
            <Route path="/analysis" element={<AnalysisPage />} />
            <Route path="/remarks" element={<RemarksPage />} />
            <Route path="/annual" element={<AnnualPage />} />
            <Route path="/exams" element={<ExamsPage />} />
            <Route path="/grading" element={<GradingPage />} />
            <Route path="/modules" element={<ModulesPage />} />
            <Route path="/transport" element={<TransportPage />} />
            <Route path="/library" element={<LibraryPage />} />
            <Route path="/inventory" element={<InventoryPage />} />
            <Route path="/timetable" element={<TimetablePage />} />
            <Route path="/pupils" element={<PupilsListPage />} />
            <Route path="/pupils/:id" element={<PupilDetailPage />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
        </Suspense>
      </BrowserRouter>
    </QueryClientProvider>
  );
}
