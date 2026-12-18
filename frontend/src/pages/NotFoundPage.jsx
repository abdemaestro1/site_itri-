import { Compass, Home } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { Button } from '../components/ui/Button';
import { EmptyState } from '../components/ui/EmptyState';

export function NotFoundPage() {
  const navigate = useNavigate();
  return (
    <div className="mx-auto max-w-2xl pt-10">
      <EmptyState
        icon={Compass}
        title="Page not found"
        description="That URL does not match any step of the workflow. Head back to the import step to start a new dataset."
        action={
          <Button onClick={() => navigate('/import')}>
            <Home className="h-4 w-4" aria-hidden="true" />
            Back to import
          </Button>
        }
      />
    </div>
  );
}
