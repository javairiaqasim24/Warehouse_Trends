import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter, Route, Routes } from 'react-router-dom'
import Layout from './components/Layout'
import './index.css'
import { ThemeProvider } from './lib/theme'
import Community from './pages/Community'
import DataManagement from './pages/DataManagement'
import Explorer from './pages/Explorer'
import LanguagesPage from './pages/Languages'
import NotFound from './pages/NotFound'
import Organizations from './pages/Organizations'
import Overview from './pages/Overview'
import RepoDetail from './pages/RepoDetail'
import Trending from './pages/Trending'

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <ThemeProvider>
      <BrowserRouter>
        <Layout>
          <Routes>
            <Route path="/" element={<Overview />} />
            <Route path="/repos" element={<Explorer />} />
            <Route path="/repos/:owner/:name" element={<RepoDetail />} />
            <Route path="/trending" element={<Trending />} />
            <Route path="/languages" element={<LanguagesPage />} />
            <Route path="/organizations" element={<Organizations />} />
            <Route path="/community" element={<Community />} />
            <Route path="/data" element={<DataManagement />} />
            <Route path="*" element={<NotFound />} />
          </Routes>
        </Layout>
      </BrowserRouter>
    </ThemeProvider>
  </React.StrictMode>,
)
