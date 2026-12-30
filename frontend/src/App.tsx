import { lazy, Suspense, type ComponentType, type ReactNode } from 'react'
import { Navigate, Route, Routes, useLocation, useParams } from 'react-router-dom'
import { useSession } from './lib/session'
import { Mark } from './ui/logo'
import { Loading } from './ui/kit'
import { Shell, type Portal } from './shell/Shell'

const pick = (load: () => Promise<any>, name: string) => lazy<ComponentType<any>>(() => load().then((m) => ({ default: m[name] })))
const Landing = lazy(() => import('./pages/Landing')), Dashboards = lazy(() => import('./pages/Landing').then((x) => ({ default: x.Dashboards }))), auth = () => import('./pages/Auth')
const Login = pick(auth, 'Login'), Forgot = pick(auth, 'Forgot'), Reset = pick(auth, 'Reset'), SignUp = pick(auth, 'SignUp'), FirstPassword = pick(auth, 'FirstPassword')
const Doc = lazy(() => import('./pages/Doc')), lists = () => import('./pages/lists'), dash = () => import('./pages/dashboards')
const List = pick(lists, 'List')
const D = Object.fromEntries(['Owner', 'Accounts'].map((n) => [n, pick(dash, n)]))
const sales = () => import('./pages/sales/screens'), stock = () => import('./pages/inventory/screens'), buy = () => import('./pages/purchase/screens'), acc = () => import('./pages/accounts/screens'), portal = () => import('./pages/portal/screens'), admin = () => import('./pages/admin/screens'), misc = () => import('./pages/misc')
const desk = () => import('./pages/sales/desk'), F = Object.fromEntries(['Sales', 'SalesMe', 'Backorders', 'Team', 'DealerDesk', 'Share'].map((n) => [n, pick(desk, n)]))
const buyDesk = () => import('./pages/purchase/desk'), Y = Object.fromEntries(['Purchase', 'Grn'].map((n) => [n, pick(buyDesk, n)]))
const floor = () => import('./pages/inventory/desk'), H = Object.fromEntries(['Inventory', 'Receive', 'Pick', 'Dispatch', 'Health', 'Waiting'].map((n) => [n, pick(floor, n)]))
const S = Object.fromEntries(['Lead', 'Customer', 'Pipeline', 'Followups', 'Visits', 'Targets'].map((n) => [n, pick(sales, n)]))
const Quote = lazy(() => import('./pages/Quote'))
const Builder = lazy(() => import('./pages/Builder'))
const I = Object.fromEntries(['Product', 'Warehouses', 'ReceiveGoods'].map((n) => [n, pick(stock, n)]))
const P = Object.fromEntries(['Reorder', 'Supplier', 'Compare', 'EnterQuote', 'NewInvoice'].map((n) => [n, pick(buy, n)]))
const A = Object.fromEntries(['Receive', 'Books'].map((n) => [n, pick(acc, n)]))
const V = Object.fromEntries(['PortalHome', 'PortalProfile', 'PortalQuote'].map((n) => [n, pick(portal, n)]))
const InvoiceForm = pick(() => import('./pages/invoice'), 'InvoiceForm'), StockBook = pick(() => import('./pages/inventory/ledger'), 'StockBook')
const Workflow = lazy(() => import('./pages/admin/Workflow'))
const Z = Object.fromEntries(['Settings', 'Roles', 'Teams', 'PriceLists', 'Setup'].map((n) => [n, pick(admin, n)]))
const boards = () => import('./pages/boards'), dealer = () => import('./pages/dealer'), ai = () => import('./pages/Assistant')
const B = Object.fromEntries(['Board', 'Modules', 'AllBoards', 'AllModules', 'Sessions', 'OwnerDay', 'Mine'].map((n) => [n, pick(boards, n)]))
const K = Object.fromEntries(['Home', 'Ledger', 'Orders', 'Payments', 'Targets', 'Documents', 'Document', 'Profile', 'Conversations', 'Tickets'].map((n) => [n, pick(dealer, n)]))
const Assistant = pick(ai, 'Assistant'), AiCalls = pick(ai, 'AiCalls'), Register = lazy(() => import('./pages/Register'))
const Week = pick(() => import('./pages/people'), 'Week')
const BOARDS: [string, string][] = [['hr', 'hr'], ['performance', 'performance'], ['bank', 'bank'], ['make', 'make'], ['service', 'service'], ['marketing', 'marketing'], ['audit', 'audit'], ['system', 'admin']]
const M = Object.fromEntries(['Approvals', 'Reports', 'Notifications', 'Account'].map((n) => [n, pick(misc, n)]))

const Splash = () => <div className="grid h-full place-items-center" style={{ color: 'var(--tone)' }}><span className="animate-pulse"><Mark size={52} /></span></div>
function Guard({ portal, children }: { portal?: Portal; children: ReactNode }) {
  const { me, loading } = useSession(), at = useLocation()
  if (loading) return <Splash />
  if (!me) return <Navigate to={`${portal ? `/enter/${portal}/login` : '/login'}?next=${encodeURIComponent(at.pathname + at.search)}`} replace />
  if (me.must_change_password) return <FirstPassword />
  if ((me.supplier_id ? 'supplier' : me.customer_id ? 'dealer' : undefined) !== portal) return <Navigate to={me.home} replace />
  return <>{children}</>
}
const Home = () => { const { me } = useSession(); return <Navigate to={me!.home} replace /> }
const Keyed2 = ({ of: C }: any) => { const { door } = useParams(); return <C key={door} /> }
const ByKind = () => { const { kind } = useParams(); return <Register key={kind} /> }
const Keyed = ({ of: C, ...p }: any) => { const { id } = useParams(); return <C key={id} {...p} /> }

export default function App() {
  return (
    <Suspense fallback={<Splash />}>
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route path="/dashboards" element={<Dashboards />} />
        <Route path="/login" element={<Login />} />
        <Route path="/enter/:door/login" element={<Keyed2 of={Login} />} />
        <Route path="/enter/:door/signup" element={<Keyed2 of={SignUp} />} />
        <Route path="/supplier/login" element={<Navigate to="/enter/supplier/login" replace />} />
        <Route path="/dealer/login" element={<Navigate to="/enter/dealer/login" replace />} />
        <Route path="/forgot" element={<Forgot />} />
        <Route path="/reset" element={<Reset />} />
        <Route path="/quote/:key" element={<Quote />} />
        <Route path="/signup" element={<SignUp />} /><Route path="/join" element={<SignUp />} />
        <Route path="/app" element={<Guard><Shell /></Guard>}>
          <Route index element={<Home />} />
          <Route path="owner" element={<><D.Owner /><B.AllBoards /></>} />
          <Route path="owner/day" element={<B.OwnerDay />} />
          <Route path="modules" element={<B.AllModules />} />
          <Route path="mine" element={<B.Mine />} />
          <Route path="assistant" element={<Assistant />} />
          <Route path="m/:kind" element={<ByKind />} />
          {BOARDS.map(([k, a]) => <Route key={k} path={k} element={<B.Board key={k} of={k} area={a} />} />)}
          <Route path="hr/week" element={<Week />} />
          <Route path="marketing/ai-calls" element={<AiCalls />} />
          <Route path="system/sessions" element={<B.Sessions />} />
          <Route path="sales" element={<F.Sales />} />
          <Route path="sales/me" element={<F.SalesMe />} />
          <Route path="sales/backorders" element={<F.Backorders />} />
          <Route path="sales/team" element={<F.Team />} />
          <Route path="sales/dealer-orders" element={<F.DealerDesk />} />
          <Route path="sales/share" element={<F.Share />} />
          <Route path="sales/leads/:id" element={<Keyed of={S.Lead} />} />
          <Route path="sales/customers/:id" element={<Keyed of={S.Customer} />} />
          <Route path="sales/pipeline" element={<S.Pipeline />} />
          <Route path="sales/followups" element={<S.Followups />} />
          <Route path="sales/visits" element={<S.Visits />} />
          <Route path="sales/targets" element={<S.Targets />} />
          <Route path="sales/quotations/:id/edit" element={<Keyed of={Builder} kind="quotation" />} />
          <Route path="sales/estimates/:id/edit" element={<Keyed of={Builder} kind="estimate" />} />
          <Route path="sales/orders/:id/edit" element={<Keyed of={Builder} kind="order" />} />
          <Route path="inventory" element={<H.Inventory />} />
          <Route path="inventory/receive" element={<H.Receive />} />
          <Route path="inventory/pick" element={<H.Pick />} />
          <Route path="inventory/dispatch" element={<H.Dispatch />} />
          <Route path="inventory/health" element={<H.Health />} />
          <Route path="inventory/backorders" element={<H.Waiting />} />
          <Route path="inventory/products/:id" element={<Keyed of={I.Product} />} />
          <Route path="inventory/reorder" element={<P.Reorder />} />
          <Route path="marketing/followups" element={<S.Followups />} />
          <Route path="performance/targets" element={<S.Targets />} />
          <Route path="audit/books" element={<A.Books />} />
          <Route path="inventory/warehouses" element={<I.Warehouses />} />
          <Route path="inventory/receipts/new" element={<I.ReceiveGoods />} />
          <Route path="warehouse" element={<Navigate to="/app/inventory" replace />} />
          <Route path="purchase" element={<Y.Purchase />} />
          <Route path="purchase/grn" element={<Y.Grn />} />
          <Route path="purchase/me" element={<Navigate to="/app/purchase" replace />} />
          <Route path="purchase/reorder" element={<P.Reorder />} />
          <Route path="purchase/suppliers/:id" element={<Keyed of={P.Supplier} />} />
          <Route path="purchase/requisitions/:id/edit" element={<Keyed of={Builder} kind="requisition" />} />
          <Route path="purchase/rfqs/new" element={<Builder kind="rfq" />} />
          <Route path="purchase/rfqs/:id/enter" element={<Keyed of={P.EnterQuote} />} />
          <Route path="purchase/compare/:id" element={<Keyed of={P.Compare} />} />
          <Route path="purchase/orders/:id/edit" element={<Keyed of={Builder} kind="po" />} />
          <Route path="purchase/invoices/new" element={<P.NewInvoice />} />
          <Route path="accounts" element={<><D.Accounts /><B.Modules area="accounts" /></>} />
          <Route path="accounts/invoices/:id" element={<Keyed of={InvoiceForm} />} />
          <Route path="inventory/ledger" element={<StockBook />} />
          <Route path="accounts/receive" element={<A.Receive />} />
          <Route path="accounts/books" element={<A.Books />} />
          <Route path="approvals" element={<M.Approvals />} />
          <Route path="reports" element={<M.Reports />} />
          <Route path="notifications" element={<M.Notifications />} />
          <Route path="account" element={<M.Account />} />
          <Route path="system/workflow/:id" element={<Keyed of={Workflow} />} />
          <Route path="admin/settings" element={<Z.Settings />} />
          <Route path="admin/roles" element={<Z.Roles />} />
          <Route path="admin/teams" element={<Z.Teams />} />
          <Route path="admin/price-lists" element={<Z.PriceLists />} />
          <Route path="admin/setup" element={<Z.Setup />} />
          <Route path="doc/:type/:id" element={<Suspense fallback={<Loading />}><Doc /></Suspense>} />
          <Route path=":area/:list" element={<List />} />
        </Route>
        <Route path="/supplier" element={<Guard portal="supplier"><Shell portal="supplier" /></Guard>}>
          <Route index element={<V.PortalHome />} />
          <Route path="profile" element={<V.PortalProfile />} />
          <Route path="rfqs/:id/quote" element={<Keyed of={V.PortalQuote} />} />
          <Route path="invoices/new" element={<P.NewInvoice portal />} />
          <Route path="notifications" element={<M.Notifications />} />
          <Route path="account" element={<M.Account />} />
          <Route path="doc/:type/:id" element={<Doc portal />} />
          <Route path=":list" element={<List portal />} />
        </Route>
        <Route path="/dealer" element={<Guard portal="dealer"><Shell portal="dealer" /></Guard>}>
          <Route index element={<K.Home />} />
          {(['Ledger', 'Orders', 'Payments', 'Targets', 'Documents', 'Profile', 'Conversations', 'Tickets'] as const).map((n) => { const X = K[n]; return <Route key={n} path={n.toLowerCase()} element={<X />} /> })}
          <Route path="doc/:type/:id" element={<K.Document />} />
          <Route path="notifications" element={<M.Notifications />} />
          <Route path="account" element={<M.Account />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Suspense>
  )
}
