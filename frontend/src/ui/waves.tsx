/** Two slow waves for the bottom of a .sheet. Each drawing repeats halfway, so the drift has no seam. */
const Wave = () => <svg viewBox="0 0 800 100" preserveAspectRatio="none"><path d="M0 50C50 20 150 20 200 50S350 80 400 50 550 20 600 50 750 80 800 50V100H0Z" /></svg>
export const Waves = ({ className = '' }: { className?: string }) => <div className={`waves ${className}`} aria-hidden><Wave /><Wave /></div>
