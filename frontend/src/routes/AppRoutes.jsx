import { Navigate, Route, Routes } from 'react-router-dom';
import DashboardLayout from '../layouts/DashboardLayout';
import AuditHistoryPage from '../pages/AuditHistoryPage';
import DashboardPage from '../pages/DashboardPage';
import EmployeesPage from '../pages/EmployeesPage';
import HomePage from '../pages/HomePage';
import MastersPage from '../pages/MastersPage';
import RosterManagementPage from '../pages/RosterManagementPage';
import RosterValidationPage from '../pages/RosterValidationPage';

function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<HomePage />} />
      <Route path="/home" element={<Navigate to="/" replace />} />
      <Route element={<DashboardLayout />}>
        <Route path="/dashboard" element={<DashboardPage />} />
        <Route path="/roster-management" element={<RosterManagementPage />} />
        <Route path="/roster-validation" element={<RosterValidationPage />} />
        <Route path="/employees" element={<EmployeesPage />} />
        <Route path="/masters" element={<MastersPage />} />
        <Route path="/audit-history" element={<AuditHistoryPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

export default AppRoutes;
