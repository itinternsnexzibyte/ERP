import {
  AlarmClock, ArrowLeftRight, ArrowRight, BadgeCheck, Banknote, BarChart3, Bell, BellRing, BookOpen, Boxes, Building2, CalendarClock, CalendarDays, Check, CircleHelp, CircleUser, ClipboardCheck, ClipboardList, Copy, FileQuestion, FileText, Gauge, Hourglass, IndianRupee,
  KanbanSquare, KeyRound, Landmark, LayoutDashboard, ListChecks, Lock, Mail, MapPin, MessageCircleQuestion, Package, PackageCheck, PackageOpen, PackageSearch, PackageX, PhoneMissed, ReceiptText, RefreshCw, Repeat, Scale, ScanBarcode, ScanLine, ScrollText, Send, Settings, ShieldCheck,
  ShoppingCart, Stamp, Star, Tags, Target, TrendingDown, TrendingUp, TriangleAlert, Truck, Undo2, UserPlus, Users, UserX, Wallet, Warehouse, X, type LucideIcon,
} from 'lucide-react'

const MAP: Record<string, LucideIcon> = {
  'alarm-clock': AlarmClock, 'arrow-left-right': ArrowLeftRight, 'arrow-right': ArrowRight, 'badge-check': BadgeCheck, banknote: Banknote, 'bar-chart': BarChart3, bell: Bell, 'bell-ring': BellRing, book: BookOpen, boxes: Boxes, building: Building2, 'calendar-clock': CalendarClock, calendar: CalendarDays, check: Check,
  user: CircleUser, 'clipboard-check': ClipboardCheck, 'clipboard-list': ClipboardList, copy: Copy, 'file-question': FileQuestion, 'file-text': FileText, gauge: Gauge, hourglass: Hourglass, 'indian-rupee': IndianRupee, kanban: KanbanSquare, key: KeyRound, landmark: Landmark, dashboard: LayoutDashboard,
  'list-checks': ListChecks, lock: Lock, mail: Mail, 'map-pin': MapPin, 'message-circle-question': MessageCircleQuestion, package: Package, 'package-check': PackageCheck, 'package-open': PackageOpen, 'package-search': PackageSearch, 'package-x': PackageX, 'phone-missed': PhoneMissed, 'receipt-text': ReceiptText,
  'refresh-cw': RefreshCw, repeat: Repeat, scale: Scale, 'scan-barcode': ScanBarcode, 'scan-line': ScanLine, scroll: ScrollText, send: Send, settings: Settings, shield: ShieldCheck, 'shopping-cart': ShoppingCart, stamp: Stamp, star: Star, tags: Tags, target: Target, 'trending-down': TrendingDown, 'trending-up': TrendingUp,
  'triangle-alert': TriangleAlert, truck: Truck, 'undo-2': Undo2, 'user-plus': UserPlus, users: Users, 'user-x': UserX, wallet: Wallet, warehouse: Warehouse, x: X,
}
export function Icon({ name, size = 18, className }: { name?: string | null; size?: number; className?: string }) {
  const I = MAP[name ?? ''] ?? CircleHelp
  return <I size={size} strokeWidth={1.9} className={className} aria-hidden />
}
