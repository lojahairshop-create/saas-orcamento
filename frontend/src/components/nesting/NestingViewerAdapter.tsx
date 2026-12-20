"use client";

import React, { useEffect, useState, useMemo } from "react";
import { useNestingStore } from "@/store/nestingStore";
import dynamic from "next/dynamic";
const NestingCanvas = dynamic(() => import("./NestingCanvas"), { ssr: false });
import { PartConfig } from "@/types/nesting";
import type { CanonicalNestingDocument } from "@/types/nestingCanonical";
import NestingVisualizer from "@/components/orcamento/NestingVisualizer";
import { adaptBudgetNesting } from "@/utils/nestingAdapters";

interface NestingViewerAdapterProps {
  isPreviewMode?: boolean;
  nesting: any[];
  contornos?: CanonicalNestingDocument;
  itens?: any[];
  sheet?: any;
  readOnly?: boolean;
}

const ENABLE_NEW_CANVAS = true;

import { SimplePreviewCanvas } from "./SimplePreviewCanvas";

export default function NestingViewerAdapter({ nesting, itens = [], readOnly = false, isPreviewMode = false, contornos }: NestingViewerAdapterProps) {
  const setSheet = useNestingStore((state) => state.setSheet);

  const [selectedSheetIndex, setSelectedSheetIndex] = useState<number>(0);

  // Derive Canonical Document
  const canonicalDoc = useMemo(() => {
    return contornos || adaptBudgetNesting(nesting, itens);
  }, [nesting, itens, contornos]);

  const hasContourPolygons = useMemo(
    () =>
      Boolean(contornos) ||
      Boolean(canonicalDoc?.sheets?.some((s) => s.placements.some((p) => Boolean(p.polygon)))),
    [contornos, canonicalDoc]
  );

  useEffect(() => {
    if (isPreviewMode || hasContourPolygons) return; // Se for preview ou contorno real SVG, ignora zustand
    if (!ENABLE_NEW_CANVAS) return;
    if (!canonicalDoc || !canonicalDoc.sheets || canonicalDoc.sheets.length === 0) {
      useNestingStore.setState({ parts: [] });
      return;
    }

    // Safely clamp selected index in case sheets array shrinks
    const safeIndex = selectedSheetIndex >= canonicalDoc.sheets.length ? 0 : selectedSheetIndex;
    if (safeIndex !== selectedSheetIndex) {
      setSelectedSheetIndex(safeIndex);
    }

    const sheetData = canonicalDoc.sheets[safeIndex];
    if (!sheetData) return;

    // Atualiza a chapa
    setSheet({
      width: sheetData.width,
      height: sheetData.height,
      thickness: sheetData.thickness || 1,
      material: sheetData.material || 'Aço',
      utilization: sheetData.utilization || 0
    });

    // Limpa peças velhas e insere novas. Hack rápido para limpar tudo:
    useNestingStore.setState({ parts: [] });

    const newParts: PartConfig[] = [];

    sheetData.placements.forEach((peca) => {
      const width = peca.width;
      const height = peca.height;

      const part: PartConfig = {
        id: peca.id,
        name: peca.name,
        quantity: 1,
        x: peca.x,
        y: peca.y,
        rotation: peca.rotation,
        engineRotated: peca.engineRotated,
        mirrorX: false,
        mirrorY: false,
        selected: false,
        locked: readOnly,
        color: '#94a3b8',
        sourceDxfId: peca.sourceItemIndex !== undefined ? peca.sourceItemIndex.toString() : peca.id,
        material: peca.material || sheetData.material || 'Aço',
        thickness: peca.thickness || sheetData.thickness || 1,
        area: width * height,
        weight: 0,
        boundingBox: { x: 0, y: 0, width, height },
        polygon: peca.polygon ? {
          id: peca.polygon.id || `poly-${peca.id}`,
          closed: true as true,
          points: peca.polygon.points,
          holes: peca.polygon.holes
        } : undefined
      };

      newParts.push(part);
    });

    useNestingStore.setState({ parts: newParts });

  }, [canonicalDoc, selectedSheetIndex, readOnly, isPreviewMode, hasContourPolygons, setSheet]);

  if (isPreviewMode || hasContourPolygons) {
    if (!canonicalDoc || !canonicalDoc.sheets || canonicalDoc.sheets.length === 0) return null;
    const safeIndex = selectedSheetIndex >= canonicalDoc.sheets.length ? 0 : selectedSheetIndex;
    const sheetData = canonicalDoc.sheets[safeIndex];
    if (!sheetData) return null;

    const origemLabel: Record<string, string> = {
      retalho: "Retalho de estoque",
      inteira: "Chapa inteira de estoque",
      estoque: "Estoque próprio",
      compra: "Compra nova",
      cliente: "Material do cliente",
    };

    const newParts = sheetData.placements.map((peca) => {
      const width = peca.width || 100;
      const height = peca.height || 100;

      const part: PartConfig = {
        id: peca.id,
        name: peca.name || peca.id,
        quantity: 1,
        x: peca.x,
        y: peca.y,
        rotation: peca.rotation || 0,
        engineRotated: Boolean(peca.engineRotated),
        mirrorX: false,
        mirrorY: false,
        selected: false,
        locked: true,
        color: '#94a3b8',
        sourceDxfId: peca.sourceItemIndex !== undefined ? peca.sourceItemIndex.toString() : peca.id,
        material: peca.material || sheetData.material || 'Aço',
        thickness: peca.thickness || sheetData.thickness || 1,
        area: width * height,
        weight: 0,
        boundingBox: { x: 0, y: 0, width, height },
        polygon: peca.polygon ? {
          id: peca.polygon.id || `poly-${peca.id}`,
          closed: true as true,
          points: peca.polygon.points,
          holes: peca.polygon.holes
        } : undefined
      };
      return part;
    });

    return (
      <div className="w-full h-full relative flex flex-col gap-3">
        {!contornos && (
          <div className="flex flex-wrap items-center justify-between gap-3 bg-white p-4 rounded-xl border border-gray-200 text-sm">
            <div className="flex flex-wrap items-center gap-3">
              <strong className="text-slate-800">
                Chapa {safeIndex + 1} de {canonicalDoc.sheets.length}
              </strong>
              <span className="text-slate-600">
                {sheetData.material || "Material"} {sheetData.thickness ? `· ${sheetData.thickness} mm` : ""} · {sheetData.width} × {sheetData.height} mm
              </span>
              {sheetData.sourceType && origemLabel[sheetData.sourceType] && (
                <span className="rounded bg-teal-50 border border-teal-200 px-2 py-0.5 text-xs font-medium text-teal-800">
                  {origemLabel[sheetData.sourceType]}
                </span>
              )}
            </div>
            <div className="flex items-center gap-4 text-xs text-slate-600">
              <span>{newParts.length} peça(s) posicionada(s)</span>
              {sheetData.utilization != null && (
                <span>
                  Aproveitamento líquido: <strong className="text-teal-700">{sheetData.utilization.toFixed(1)}%</strong>
                </span>
              )}
            </div>
          </div>
        )}
        {canonicalDoc.sheets.length > 1 && (
          <div className="flex flex-wrap gap-2 p-2">
            {canonicalDoc.sheets.map((_, idx) => (
              <button
                key={idx}
                onClick={() => setSelectedSheetIndex(idx)}
                className={`px-3 py-1 rounded shadow text-sm font-medium ${idx === safeIndex ? 'bg-teal-600 text-white' : 'bg-white text-slate-700 hover:bg-slate-50'}`}
              >
                Chapa {idx + 1}
              </button>
            ))}
          </div>
        )}
        <div className="flex-1 rounded-xl overflow-hidden border border-slate-200">
          <SimplePreviewCanvas
            sheet={{ width: sheetData.width, height: sheetData.height }}
            parts={newParts}
            contourMode={hasContourPolygons}
          />
        </div>
      </div>
    );
  }

  if (!ENABLE_NEW_CANVAS) {
    return <NestingVisualizer nestingJson={nesting} />;
  }

  if (!canonicalDoc || !canonicalDoc.sheets || canonicalDoc.sheets.length === 0) {
    return (
      <div className="py-16 text-center text-slate-500 font-semibold bg-white border border-gray-200 rounded-xl flex flex-col gap-2 items-center">
        <span>Nenhum arranjo salvo ou disponível.</span>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      {/* Controles de Navegação */}
      <div className="flex items-center gap-4 bg-white p-4 rounded-xl border border-gray-200">
        <div className="flex flex-col">
          <label className="text-xs font-bold text-slate-500 mb-1">Chapa</label>
          <select
            className="border border-gray-300 rounded px-3 py-1.5 text-sm"
            value={selectedSheetIndex}
            onChange={(e) => setSelectedSheetIndex(Number(e.target.value))}
          >
            {canonicalDoc.sheets.map((sheet, i) => (
              <option key={sheet.id || i} value={i}>
                Chapa {i + 1} - {sheet.material || 'Material Genérico'} ({sheet.width}x{sheet.height}) - Aproveitamento: {sheet.utilization?.toFixed(1) || 0}%
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* Renderiza o Canvas envolto numa div controlada */}
      <div className="h-[750px] w-full rounded-xl overflow-hidden border border-gray-200 shadow-sm relative">
        <NestingCanvas />
      </div>
    </div>
  );
}
