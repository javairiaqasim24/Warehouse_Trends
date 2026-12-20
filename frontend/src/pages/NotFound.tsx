import { Link } from 'react-router-dom'
import { Empty } from '../components/ui'

export default function NotFound() {
  return (
    <div className="mx-auto mt-16 max-w-lg">
      <Empty title="Page not found" icon="🧭">
        <Link className="font-semibold text-lavender-600" to="/">Back to the overview</Link>
      </Empty>
    </div>
  )
}
