import { useEffect, useState } from "react";
import { api } from "./api";

/** Whether the server has AI switched on (an API key set and AQAS_AI_ENABLED). */
export function useAiAvailable(): boolean {
  const [available, setAvailable] = useState(false);
  useEffect(() => {
    let current = true;
    api
      .health()
      .then((h) => current && setAvailable(h.ai_available))
      .catch(() => current && setAvailable(false));
    return () => {
      current = false;
    };
  }, []);
  return available;
}
