export const Mark = ({ size = 32, mono }: { size?: number; mono?: boolean }) => (
  <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden><path d="M7 24V13l6-5 6 11 6-5V8" fill="none" stroke="currentColor" strokeWidth="3.6" strokeLinejoin="round" strokeLinecap="round" /><circle cx="7" cy="25" r="3" fill={mono ? 'currentColor' : '#ff8a4c'} /><circle cx="25" cy="7" r="3" fill={mono ? 'currentColor' : '#2dd4bf'} /></svg>
)
export const Logo = ({ size = 30 }: { size?: number }) => <span className="display inline-flex items-center gap-2 text-[19px]"><Mark size={size} />NexziByte</span>
