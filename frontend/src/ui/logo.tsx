/** The company this ERP belongs to. Documents use the name saved under Administration, Rules and company. */
export const COMPANY = 'Bhavya Sales Corporation'

export const Mark = ({ size = 32, mono }: { size?: number; mono?: boolean }) => (
  <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden><path d="M9 25V7h7.5a4.5 4.5 0 0 1 0 9H9h9a4.5 4.5 0 0 1 0 9H9" fill="none" stroke="currentColor" strokeWidth="3.6" strokeLinejoin="round" strokeLinecap="round" /><circle cx="9" cy="25" r="3" fill={mono ? 'currentColor' : '#d08c9b'} /><circle cx="9" cy="7" r="3" fill={mono ? 'currentColor' : '#d08c9b'} /></svg>
)
export const Logo = ({ size = 30 }: { size?: number }) => <span className="display inline-flex items-center gap-2 text-[19px]"><Mark size={size} />{COMPANY}</span>

/** The logo is dark on white, so it keeps its own white label on every background. */
export const CoPowered = ({ className = '' }: { className?: string }) => <span className={`inline-flex items-center gap-2.5 text-[13px] ${className}`}>Co-powered by<img src="/nexzibyte.png" alt="NexziByte Solutions Pvt Ltd" width={109} height={32} className="h-8 w-auto rounded-md bg-white px-1.5 py-0.5" /></span>
