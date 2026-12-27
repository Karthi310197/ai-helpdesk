import { Navigate, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import ProtectedRoute from "./components/ProtectedRoute";
import ArticleList from "./pages/ArticleList";
import ArticlePage from "./pages/ArticlePage";
import Dashboard from "./pages/Dashboard";
import GroupList from "./pages/GroupList";
import InteractionList from "./pages/InteractionList";
import Login from "./pages/Login";
import NewTicket from "./pages/NewTicket";
import ProfilePage from "./pages/Profile";
import Register from "./pages/Register";
import SelfService from "./pages/SelfService";
import TicketDetailPage from "./pages/TicketDetailPage";
import TicketList from "./pages/TicketList";
import UserList from "./pages/UserList";
import ProblemDetailPage from "./pages/ProblemDetailPage";
import ProblemList from "./pages/ProblemList";
import ChangeDetailPage from "./pages/ChangeDetailPage";
import ChangeList from "./pages/ChangeList";
export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/register" element={<Register />} />
      <Route element={<ProtectedRoute />}>
        <Route element={<Layout />}>
          <Route index element={<TicketList />} />
          <Route path="tickets/new" element={<NewTicket />} />
          <Route path="tickets/:id" element={<TicketDetailPage />} />
          <Route path="help" element={<SelfService />} />
          <Route path="interactions" element={<InteractionList />} />
          <Route path="dashboard" element={<Dashboard />} />
          <Route path="profile" element={<ProfilePage />} />
          <Route path="users" element={<UserList />} />
          <Route path="groups" element={<GroupList />} />
          <Route path="knowledge" element={<ArticleList />} />
          <Route path="knowledge/new" element={<ArticlePage />} />
          <Route path="knowledge/:id" element={<ArticlePage />} />
          <Route path="problems" element={<ProblemList />} />
          <Route path="problems/:id" element={<ProblemDetailPage />} />
          <Route path="changes" element={<ChangeList />} />
          <Route path="changes/:id" element={<ChangeDetailPage />} />
        </Route>
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}