/**
 * 【页面名称】Agent 架构图
 * 【页面路径】agent管理->Agent 架构图 /agents/architecture
 * 【页面业务场景描述】根据实际派发关系分配各分支的绘图空间，窄屏改为从左向右阅读。
 */
import type { GraphSeriesOption } from "echarts/charts";
import type { AgentArchitecture, ArchitectureNode } from "./api/agentArchitecture";

const colors = [
  { stroke: "#468052", fill: "#e4f2e3", text: "#285737" },
  { stroke: "#447c9c", fill: "#e4f1f9", text: "#285778" },
  { stroke: "#ab753a", fill: "#fff1dc", text: "#85511b" },
];

export function branchesOf(data: AgentArchitecture, expanded: boolean) {
  const byId = new Map(data.nodes.map(node => [node.id, node]));
  const children = new Map<string, ArchitectureNode[]>();
  for (const edge of data.edges) {
    const target = byId.get(edge.target);
    if (!target || (!expanded && target.type === "capability")) continue;
    const group = children.get(edge.source) ?? [];
    group.push(target);
    children.set(edge.source, group);
  }
  const root = data.nodes.find(node => node.type === "master")!;
  const branches = (children.get(root.id) ?? []).map(agent => ({
    agent, items: children.get(agent.id) ?? [],
  }));
  const slots = branches.reduce((total, branch) => total + Math.max(1, branch.items.length), 0);
  return { root, branches, slots };
}

export function graphSeries(tree: ReturnType<typeof branchesOf>, width: number, height: number): GraphSeriesOption {
  const { root, branches, slots } = tree;
  const sideways = width < Math.max(690, slots * 106);
  const detailed = branches.some(branch => branch.items.length);
  const length = sideways ? height : width;
  const depth = sideways ? width : height;
  const spacing = .2;
  const step = length / (Math.max(1, slots) + spacing * Math.max(0, branches.length - 1));
  const points: { x: number; y: number }[] = [];
  const data: NonNullable<GraphSeriesOption["data"]> = [];
  const links: NonNullable<GraphSeriesOption["links"]> = [];

  function place(node: ArchitectureNode, center: number, level: number, group: number) {
    const master = node.type === "master", leaf = node.type === "capability";
    const color = colors[group % colors.length];
    const position = detailed ? [0.16, 0.5, 0.84][level] : [0.27, 0.73][level];
    const point = sideways ? { x: depth * position, y: center } : { x: center, y: depth * position };
    points.push(point);
    const boxWidth = sideways
      ? Math.min(142, width * (master ? .23 : .31))
      : master ? 186 : Math.min(leaf ? 138 : 174, (leaf ? step : width / branches.length) - 14);
    const boxHeight = sideways ? Math.min(step - 8, leaf ? 42 : 54) : master ? 68 : leaf ? 44 : 58;
    const narrow = sideways && boxWidth < 120;
    const label = narrow ? node.name.replace(" Agent", "\nAgent") : node.name;
    data.push({
      id: node.id, name: node.name, ...point, symbolSize: [boxWidth, boxHeight],
      itemStyle: {
        color: master ? "#335924" : leaf ? "#ffffff" : color.fill,
        borderColor: master ? "#335924" : color.stroke, borderWidth: leaf ? 1 : 1.5,
        shadowColor: "rgba(36, 74, 45, .09)", shadowBlur: 8, shadowOffsetY: 3,
      },
      label: {
        show: true, position: "inside", formatter: () => label, width: boxWidth - 8, overflow: "truncate",
        fontWeight: leaf ? 500 : 600, fontSize: narrow ? 12 : master ? 18 : leaf ? 13 : 15,
        lineHeight: narrow ? 17 : 21, color: master ? "#fff" : color.text,
      },
    });
  }

  place(root, length / 2, 0, 0);
  let offset = 0;
  branches.forEach(({ agent, items }, group) => {
    const span = Math.max(1, items.length);
    place(agent, (offset + span / 2) * step, 1, group);
    const color = colors[group % colors.length].stroke;
    links.push({ source: root.id, target: agent.id, lineStyle: { color, width: 2 } });
    items.forEach((item, index) => {
      place(item, (offset + index + .5) * step, 2, group);
      links.push({ source: agent.id, target: item.id, lineStyle: { color, type: "dashed" } });
    });
    offset += span + spacing;
  });
  // 固定节点边界，避免 ECharts 把最外侧节点中心拉到画布边缘。
  const xs = points.map(p => p.x), ys = points.map(p => p.y);
  // 单行或单列时与 ECharts 的坐标范围一致，两端各留 1px，避免绘图区宽高为零。
  const padX = Math.min(...xs) === Math.max(...xs) ? 1 : 0;
  const padY = Math.min(...ys) === Math.max(...ys) ? 1 : 0;
  return {
    type: "graph", layout: "none", symbol: "roundRect", data, links,
    left: Math.min(...xs) - padX, right: width - Math.max(...xs) - padX,
    top: Math.min(...ys) - padY, bottom: height - Math.max(...ys) - padY,
    roam: true, draggable: true, scaleLimit: { min: .65, max: 2.5 }, nodeScaleRatio: 0,
    lineStyle: { width: 1.5, opacity: .65 },
    emphasis: { focus: "adjacency", lineStyle: { width: 3, opacity: 1 } },
  };
}
