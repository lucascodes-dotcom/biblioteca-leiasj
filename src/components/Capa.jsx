import { useState } from "react";
import { BookOpen } from "lucide-react";

export default function Capa({ url }) {
  const [falhou, setFalhou] = useState(false);
  return url && !falhou
    ? <img loading="lazy" src={url} alt="" onError={() => setFalhou(true)} />
    : <div className="capa-padrao" aria-hidden="true"><BookOpen size={38} /></div>;
}
