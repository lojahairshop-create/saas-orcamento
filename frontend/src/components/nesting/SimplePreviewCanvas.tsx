import React, { useRef, useEffect, useState } from 'react';
import { Stage, Layer, Rect, Group } from 'react-konva';
import { PartItem } from './PartItem';
import { PartConfig } from '../../types/nesting';

interface SimplePreviewCanvasProps {
  sheet: { width: number; height: number };
  parts: PartConfig[];
  contourMode?: boolean;
}

export const SimplePreviewCanvas: React.FC<SimplePreviewCanvasProps> = ({ sheet, parts, contourMode = false }) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const [dimensions, setDimensions] = useState({ width: 800, height: 600 });
  
  // Calculate scale and position to fit the sheet in the container
  const padding = 40;
  let scale = 1;
  let x = padding;
  let y = padding;

  if (dimensions.width > 0 && dimensions.height > 0 && sheet.width > 0 && sheet.height > 0) {
    const scaleX = (dimensions.width - padding * 2) / sheet.width;
    const scaleY = (dimensions.height - padding * 2) / sheet.height;
    scale = Math.min(scaleX, scaleY);
    
    // Center it
    x = (dimensions.width - sheet.width * scale) / 2;
    y = (dimensions.height - sheet.height * scale) / 2;
  }

  useEffect(() => {
    const updateSize = () => {
      if (containerRef.current) {
        setDimensions({
          width: containerRef.current.offsetWidth,
          height: containerRef.current.offsetHeight,
        });
      }
    };
    
    updateSize();
    window.addEventListener('resize', updateSize);
    return () => window.removeEventListener('resize', updateSize);
  }, []);

  if (contourMode) {
    const ring = (points:number[]) => points.reduce((d,v,i)=>i%2===0?d+(i===0?"M":" L")+v+" "+points[i+1]:d,"")+" Z";
    const sw=Math.max(sheet.width,sheet.height)/500;
    return <svg role="img" aria-label="Arranjo de contornos reais" viewBox={`0 0 ${sheet.width} ${sheet.height}`} className="w-full max-h-[65vh] min-h-48 bg-slate-900" preserveAspectRatio="xMidYMid meet">
      <g transform={`translate(0 ${sheet.height}) scale(1 -1)`}>
        <rect width={sheet.width} height={sheet.height} fill="#1e293b" stroke="#94a3b8" strokeWidth={sw}/>
        {parts.map((part,i)=>part.polygon&&<path key={part.id} transform={`translate(${part.x} ${part.y}) rotate(${part.rotation})`} d={[ring(part.polygon.points),...(part.polygon.holes||[]).map(ring)].join(" ")} fill={["#34d399","#60a5fa","#fbbf24","#c084fc"][i%4]} fillRule="evenodd" stroke="#0f172a" strokeWidth={sw}><title>{part.name} · {part.rotation.toFixed(2)}°</title></path>)}
      </g>
    </svg>;
  }
  return (
    <div className="w-full h-full bg-slate-900" ref={containerRef}>
      <Stage width={dimensions.width} height={dimensions.height}>
        <Layer x={x} y={y} scaleX={scale} scaleY={scale}>
          {/* Sheet */}
          <Rect
            x={0}
            y={0}
            width={sheet.width}
            height={sheet.height}
            fill="#1e293b"
            stroke="#475569"
            strokeWidth={2 / scale}
          />
          {/* Parts */}
          <Group>
            {parts.map(part => (
              <PartItem
                key={part.id}
                part={{ ...part, locked: true, selected: false }}
                status="ok"
                debugMode={false}
                onSelect={() => {}}
                onDragEnd={() => {}}
              />
            ))}
          </Group>
        </Layer>
      </Stage>
    </div>
  );
};
