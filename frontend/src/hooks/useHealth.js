import { useEffect, useState } from 'react';
import { fetchHealth } from '../services/api';

export function useHealth() {
  const [health, setHealth] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    let active = true;

    async function check() {
      try {
        const data = await fetchHealth();
        if (active) {
          setHealth(data);
          setError(null);
        }
      } catch (err) {
        if (active) {
          setError(err.message || 'Backend unreachable');
        }
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    }

    check();
    return () => {
      active = false;
    };
  }, []);

  return { health, loading, error };
}
