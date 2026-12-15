import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { ThemeProvider } from './context/ThemeContext'
import { AuthProvider } from './context/AuthContext'
import Home from './pages/Home'
import NotFound from './pages/NotFound'
import Login from './pages/Login'
import OAuthCallback from './pages/OAuthCallback'
import FindPassword from './pages/FindPassword'
import ResetPassword from './pages/ResetPassword'
import Signup from './pages/SignUp'
import SignupPending from './pages/SignupPending'
import ProductList from './pages/ProductList'
import ProductReport from './pages/ProductReport'
import Compare from './pages/Compare'
import Timing from './pages/Timing'
import Recommend from './pages/Recommend'
import Trend from './pages/Trend'
import Admin from './pages/Admin'
import MyPage from './pages/MyPage'
import Alerts from './pages/Alerts'
import B2BHome from './pages/B2BHome'
import B2BAnalysis from './pages/B2BAnalysis'
import Chat from './pages/Chat'
import Privacy from './pages/Privacy'
import Terms from './pages/Terms'
import AccountDeletion from './pages/AccountDeletion'
import SocialSignup from './pages/SocialSignup'

export default function App() {
  return (
    <ThemeProvider>
      <AuthProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/"                  element={<Home />} />
            <Route path="/home"              element={<Home />} />
            <Route path="/login"             element={<Login />} />
            <Route path="/oauth/callback"    element={<OAuthCallback />} />
            <Route path="/oauth/signup"      element={<SocialSignup />} />
            <Route path="/signup"            element={<Signup />} />
            <Route path="/find-password"     element={<FindPassword />} />
            <Route path="/reset-password"    element={<ResetPassword />} />
            <Route path="/signup/pending"   element={<SignupPending />} />
            <Route path="/products/:category" element={<ProductList />} />
            <Route path="/report/:productId" element={<ProductReport />} />
            <Route path="/compare"           element={<Compare />} />
            <Route path="/timing"            element={<Timing />} />
            <Route path="/recommend"         element={<Recommend />} />
            <Route path="/trend"             element={<Trend />} />
            <Route path="/admin"             element={<Admin />} />
            <Route path="/mypage"            element={<MyPage />} />
            <Route path="/alerts"            element={<Alerts />} />
            <Route path="/b2b"               element={<B2BHome />} />
            <Route path="/b2b/analysis"      element={<B2BAnalysis />} />
            {/* 결제는 출시에서 뺐다. 옛 요금제 주소로 들어오면 B2B 홈으로 보낸다 */}
            <Route path="/b2b/pricing"       element={<Navigate to="/b2b" replace />} />
            <Route path="/chat"              element={<Chat />} />
            <Route path="/privacy"           element={<Privacy />} />
            <Route path="/terms"             element={<Terms />} />
            <Route path="/account-deletion"  element={<AccountDeletion />} />
            <Route path="*"                  element={<NotFound />} />
          </Routes>
        </BrowserRouter>
      </AuthProvider>
    </ThemeProvider>
  )
}
