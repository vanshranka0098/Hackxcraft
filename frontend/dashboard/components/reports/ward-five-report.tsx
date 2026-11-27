import {
  CircleDot,
  Cog,
  Droplets,
  Footprints,
  Gauge,
  SeparatorHorizontal,
  Signpost,
  X,
  Zap,
} from 'lucide-react'
import { Button } from '@/components/ui/button'

const mapReference = '/media/ward-five-transit-map.png'

const defects = [
  { icon: CircleDot, name: 'Potholes', count: '184 active', active: '72', repaired: '112', locations: 'C.G. Road Corridor, key intersections' },
  { icon: Zap, name: 'Cracks', count: '14.8 km total length', active: '6.3 km', repaired: '8.5 km', locations: 'Stadium Rd, Navrangpura, main avenues' },
  { icon: Droplets, name: 'Waterlogging', count: '12 chronic zones', active: '5', repaired: '7', locations: 'Vadaj Area, key junctions' },
  { icon: Signpost, name: 'Missing Signboards', count: '31 units', active: '9', repaired: '22', locations: 'Near schools, major crossroads, junctions' },
  { icon: Footprints, name: 'Zebra Crossing', count: '24 faded/missing', active: '8', repaired: '16', locations: 'Main transit routes, priority areas' },
  { icon: SeparatorHorizontal, name: 'Missing/Broken Dividers', count: '18 compromised spans', active: '7', repaired: '11', locations: 'C.G. Road, Stadium Rd medians' },
]

export function WardFiveReport({ onClose }: { onClose: () => void }) {
  return (
    <section className="ward-five-report" role="dialog" aria-modal="true" aria-labelledby="ward-report-title" onClick={(event) => event.stopPropagation()}>
      <header className="ward-report-header">
        <div className="ward-report-department"><span className="ward-report-seal"><Cog aria-hidden="true" /></span><strong>Ahmedabad Road<br />Maintenance Dept</strong></div>
        <h2 id="ward-report-title">Ward 5 Road Condition &amp; Defect Report</h2>
        <p className="ward-report-target"><strong>Target Location:</strong> Ward 5 (Entire Area), Ahmedabad<br />(Vadaj Area)</p>
        <Button variant="outline" size="icon" className="ward-report-close" type="button" onClick={onClose} aria-label="Close Ward 5 report"><X aria-hidden="true" /></Button>
      </header>
      <div className="ward-report-meta">
        <strong className="ward-report-priority">High priority: action required <span>(Ward-wide review)</span></strong>
        <p><strong>Document ID:</strong> RCR-W5-2026-0042</p>
        <p><strong>Inspection Date:</strong> September 11, 2026</p>
      </div>
      <div className="ward-report-columns">
        <div className="ward-report-left-column">
          <section aria-labelledby="ward-summary-title">
            <h3 id="ward-summary-title">1. Executive summary</h3>
            <p className="ward-report-summary">A comprehensive assessment of Ward 5 indicates significant structural deficiencies. Multiple critical issues, including severe surface wear and drainage failures, are widespread and require immediate attention.</p>
          </section>
          <section aria-labelledby="ward-defects-title">
            <h3 id="ward-defects-title">3. Ward-wide defect breakdown</h3>
            <div className="ward-defect-table-scroll"><table className="ward-defect-table"><caption className="sr-only">Ward 5 road defects and repair status</caption><thead><tr><th scope="col">Defect Type</th><th scope="col">Total Count / Spread</th><th scope="col">Still Active</th><th scope="col">Repaired</th><th scope="col">Primary Ward Locations</th></tr></thead><tbody>{defects.map(({ icon: Icon, name, count, active, repaired, locations }) => <tr key={name}><th scope="row"><span><Icon aria-hidden="true" />{name}</span></th><td>{count}</td><td>{active}</td><td>{repaired}</td><td>{locations}</td></tr>)}</tbody></table></div>
          </section>
          <div className="ward-report-score"><Gauge aria-hidden="true" /><strong>Overall road score</strong><b>46 <span>/ 100</span></b><small>Aggregate score for total Ward 5 assets</small></div>
          <ul className="ward-report-highlights"><li>Severely compromised transit routes impacting vehicle speeds</li><li>Structural degradation accelerated by monsoon waterlogging</li><li>Critical pedestrian hazards from faded zebra crossings &amp; broken dividers</li></ul>
        </div>
        <div className="ward-report-right-column">
          <section aria-labelledby="ward-map-title">
            <h3 id="ward-map-title">2. Geographical location (Ward 5 map)</h3>
            <div className="ward-report-map-frame"><div className="ward-report-map"><img className="ward-report-map-image" src={mapReference} width={1024} height={1024} alt="Map of Ahmedabad showing Ward 5 roads and transit corridors" /></div><p>Flagged Transit Corridors &amp; Key Areas: (1) Sabarmati River Crossing, (2) Stadium Road, (3) C.G. Road Transit Line, (4) Navrangpura, (5) Vadaj Area.</p></div>
          </section>
          <section className="ward-action-plan" aria-labelledby="ward-actions-title">
            <h3 id="ward-actions-title">5. Recommended action plan</h3>
            <ul><li>Issue emergency repair mobilization under Ward Work Order WO-2026-1042.</li><li>Deploy rapid cold/hot-mix patching crews for potholes within 24 to 48 hours.</li><li>Re-stripe faded zebra crossings.</li><li>Reinstall damaged dividers and signboards.</li></ul>
          </section>
        </div>
      </div>
      <footer className="ward-report-footer"><p>Report Status: <strong>Approved for action</strong></p><div className="ward-report-approvals"><span>Official Sign-off</span><div><b>Inspector Sign-off</b><b>Ward Engineer Approval</b></div></div></footer>
    </section>
  )
}
