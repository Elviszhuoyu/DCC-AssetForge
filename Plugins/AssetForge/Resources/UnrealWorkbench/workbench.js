"use strict";

const fragmentToken = new URLSearchParams(location.hash.slice(1)).get("token");
if (fragmentToken) {
  sessionStorage.setItem("assetForgeSession", fragmentToken);
  history.replaceState(null, "", location.pathname);
}

const token = fragmentToken || sessionStorage.getItem("assetForgeSession");
const content = document.querySelector("#workbench");
const feedback = document.querySelector("#feedback");
const statusDot = document.querySelector("#statusDot");
const connDot = document.querySelector("#connDot");
const connText = document.querySelector("#connText");
const versionPill = document.querySelector("#versionPill");
const settingsModal = document.querySelector("#settingsModal");
const darkTooltip = document.querySelector("#darkTooltip");
const tabs = [...document.querySelectorAll("[data-mode]")];
const modes = ["gate", "disk", "review"];
const state = {};
const startingMode = sessionStorage.getItem("assetForgeMode");
let mode = modes.includes(startingMode) ? startingMode : "gate";
let pending = false;
let lookdevTimer = null;
let connected = false;

const SVG_NS = "http://www.w3.org/2000/svg";
const ICONS = {
  box: '<path d="M12 3 20 7.5v9L12 21l-8-4.5v-9L12 3Z"/><path d="M12 12l8-4.5M12 12 4 7.5M12 12v9"/>',
  folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7Z"/>',
  folderOpen: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v1H3V7Z"/><path d="M3 10h18l-1.6 8a2 2 0 0 1-2 1.6H6.6a2 2 0 0 1-2-1.6L3 10Z"/>',
  shield: '<path d="M12 3 19 6v6c0 4.5-3 7.8-7 9-4-1.2-7-4.5-7-9V6l7-3Z"/><path d="m9 12 2 2 4-4"/>',
  sliders: '<path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M2 14h4M10 8h4M18 16h4"/>',
  layers: '<path d="m12 2 9 5-9 5-9-5 9-5Z"/><path d="m3 12 9 5 9-5"/><path d="m3 17 9 5 9-5"/>',
  file: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  chev: '<path d="m6 9 6 6 6-6"/>',
  tag: '<path d="M20.6 13.4 13.4 20.6a2 2 0 0 1-2.8 0L2 12V2h10l8.6 8.6a2 2 0 0 1 0 2.8Z"/><circle cx="7" cy="7" r="1.3"/>',
  refresh: '<path d="M3 12a9 9 0 1 0 3-6.7L3 8M3 3v5h5"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  check: '<path d="m5 12.5 4.2 4.2L19 7"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  edit: '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4 12.5-12.5Z"/>',
  copy: '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
  trash: '<path d="M3 6h18"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6M14 11v6"/>',
  listChecks: '<path d="m3 7 2 2 4-4"/><path d="m3 17 2 2 4-4"/><path d="M13 7h8M13 17h8"/>',
};
const TAG_COLORS = ["#2DD4BF", "#60A5FA", "#A78BFA", "#F472B6", "#F59E0B", "#22C55E", "#EF4444", "#94A3B8"];

// Authentic monochrome DCC emblems: Simple Icons (CC0 1.0), Devicon (MIT), File Icons (MIT).
const DCC_MARKS = {
  maya: {
    label: "Maya",
    viewBox: "0 0 24 24",
    svg: "<path fill=\"currentColor\" d=\"M4.348 0L.69 2.203v16.875l3.657-2.203h17.297V1.219c0-.67-.551-1.219-1.22-1.219H4.349zm18.297 3.75v14.125H4.627l-1.943 1.17v3.736c0 .67.55 1.219 1.218 1.219H23.31V3.75zm-14.471.025h2.937l1.885 7.508l1.977-7.48l-.012-.028h2.857v9.354h-2.216v-6.04l-1.565 6.026v.014h-2.203l-1.656-6.28v6.28H8.174zm1.33 14.762h1.18l1.068 3.543h-.902l-.217-.773H9.568l-.197.773h-.88zm1.918 0h.932l.648 1.494l.643-1.494h.894l-1.113 2.133v1.41h-.887v-1.406zm3.826 0h1.18l1.068 3.543h-.9l-.217-.773h-1.065l-.197.773h-.88zm-5.156.582l-.362 1.53h.73zm5.744 0l-.36 1.53h.73z\"/>",
  },
  blender: {
    label: "Blender",
    viewBox: "0 0 24 24",
    svg: "<path fill=\"currentColor\" d=\"M12.51 13.214c.046-.8.438-1.506 1.03-2.006a3.42 3.42 0 0 1 2.212-.79c.85 0 1.631.3 2.211.79c.592.5.983 1.206 1.028 2.005c.045.823-.285 1.586-.865 2.153a3.4 3.4 0 0 1-2.374.938a3.4 3.4 0 0 1-2.376-.938c-.58-.567-.91-1.33-.865-2.152M7.35 14.831c.006.314.106.922.256 1.398a7.4 7.4 0 0 0 1.593 2.757a8.2 8.2 0 0 0 2.787 2.001a8.95 8.95 0 0 0 3.66.76a9 9 0 0 0 3.657-.772a8.3 8.3 0 0 0 2.785-2.01a7.4 7.4 0 0 0 1.592-2.762a7 7 0 0 0 .25-3.074a7.1 7.1 0 0 0-1.016-2.779a7.8 7.8 0 0 0-1.852-2.043h.002L13.566 2.55l-.02-.015c-.492-.378-1.319-.376-1.86.002c-.547.382-.609 1.015-.123 1.415l-.001.001l3.126 2.543l-9.53.01h-.013c-.788.001-1.545.518-1.695 1.172c-.154.665.38 1.217 1.2 1.22V8.9l4.83-.01l-8.62 6.617l-.034.025c-.813.622-1.075 1.658-.563 2.313c.52.667 1.625.668 2.447.004L7.414 14s-.069.52-.063.831zm12.09 1.741c-.97.988-2.326 1.548-3.795 1.55c-1.47.004-2.827-.552-3.797-1.538a4.5 4.5 0 0 1-1.036-1.622a4.28 4.28 0 0 1 .282-3.519a4.7 4.7 0 0 1 1.153-1.371c.942-.768 2.141-1.183 3.396-1.185c1.256-.002 2.455.41 3.398 1.175c.48.391.87.854 1.152 1.367a4.3 4.3 0 0 1 .522 1.706a4.2 4.2 0 0 1-.239 1.811a4.5 4.5 0 0 1-1.035 1.626\"/>",
  },
  "3dsmax": {
    label: "3ds Max",
    viewBox: "0 0 128 128",
    svg: "<path fill=\"currentColor\" d=\"M23.278 0v89.349h91.608V6.024A6.016 6.016 0 0 0 108.863 0Zm-1.003.386L3.702 11.578v89.18l18.573-11.191Zm46.021 18.187c10.157 0 17.453 5.15 17.453 12.517v2.718c0 4.22-4.006 7.87-8.941 9.014c4.935.858 10.872 4.22 10.872 10.729v3.363c0 8.083-8.08 14.02-19.025 14.02c-14.02 0-19.029-7.368-19.816-14.736h11.732c.357 3.004 2.432 5.865 7.439 5.865c4.363 0 7.225-2.074 7.225-6.58V53.98c0-5.436-5.437-6.366-9.013-6.366h-3.863v-8.369h3.863c3.576 0 7.225-1.145 7.225-5.294v-1.716c0-3.29-2.219-4.935-5.867-4.935c-4.22 0-6.15 2.647-6.437 5.794H49.412c.357-7.654 7.01-14.521 18.884-14.521m47.594 1.003v70.777H22.918l-9.051 5.453v25.669A6.525 6.525 0 0 0 20.392 128h103.906V19.576ZM40.96 98.751h5.963l3.823 15.233l4.012-15.178l-.028-.055h5.8v18.974h-4.5v-12.25l-3.17 12.223v.027h-4.473l-3.36-12.739v12.74H40.96zm27.425 0H74.7l5.72 18.974h-4.824l-1.167-4.147h-5.692l-1.057 4.147h-4.717zm13.994 0h5.179l3.198 6.045h.027l3.28-6.045h5.014l-5.394 8.54l5.99 10.434h-5.339l-3.658-7.154l-3.714 7.154h-5.206l5.99-10.029zm-10.849 3.118l-1.925 8.186h3.904z\"/>",
  },
  houdini: {
    label: "Houdini",
    viewBox: "0 0 24 24",
    svg: "<path fill=\"currentColor\" d=\"M0 19.635V24h3.824A8.66 8.66 0 0 1 0 19.635m16.042-4.555c0-4.037-3.253-7.92-8.111-8.089C4.483 6.873 1.801 8.136 0 10.005v4.209c1.224-3.549 4.595-5.158 7.419-5.128c3.531.041 6.251 2.703 6.275 5.72c0 2.878-1.183 4.992-4.436 5.516c-1.774.296-4.548-.754-4.436-3.434c.065-1.381 1.138-2.162 2.366-2.106c-1.207 1.618.39 2.801 1.52 2.561a2.51 2.51 0 0 0 1.966-2.502c0-1.017-.958-2.662-3.333-2.6c-2.936.068-4.785 2.183-4.85 4.797c-.071 3.28 3.007 5.457 6.174 5.483c4.633.059 7.395-2.984 7.377-7.441M0 0v6.906a12.86 12.86 0 0 1 7.931-2.609c6.801 0 11.134 4.762 11.131 10.765c0 4.17-1.946 7.308-4.995 8.938H24V0z\"/>",
  },
  cinema4d: {
    label: "Cinema 4D",
    viewBox: "0 0 24 24",
    svg: "<path fill=\"currentColor\" d=\"M12.052 0C5.394-.007-.003 5.412 0 11.976C.003 18.654 5.475 23.981 11.978 24c6.535.02 12.057-5.306 12.022-11.998c-.009-1.665-.53-5.371-1.84-5.276c-1.98.145-2.159 4.12-2.377 5.407c-.417 2.46-1.346 5.08-2.953 6.99c-1.88 2.359-4.697 3.634-7.662 3.158c-3.55-.564-5.893-3.278-6.68-5.201c-.753-1.723-1.035-4.162-.07-6.324c1.16-2.766 3.734-4.632 6.28-5.584c2.006-.827 4.103-1.151 5.357-1.375c2.516-.5 2.855-1.463 2.814-2.149c-.015-.252-.256-.724-.785-.943C15.03.269 13.268.001 12.052 0m5.098 1.342c.139.398.088.85-.148 1.256c-.325.56-.972 1.05-1.897 1.29c-1.636.428-2.976.554-4.34.96c-1.312.39-3.397 1.018-5.316 2.552c-.268.842-.341 1.892-.369 2.662c.15 5.014 4.557 8.884 9.17 8.682c.853-.037 1.921-.261 2.912-.68a13.6 13.6 0 0 0 1.387-2.683l.002-.002v-.002c.424-1.03.606-1.836.8-2.793c.32-1.565.202-2.88 1.012-4.758c.251-.582.71-1.113 1.258-1.346c.25-.105.522-.133.79-.072c-.89-2.471-3.115-4.326-5.26-5.066z\"/>",
  },
  zbrush: {
    label: "ZBrush",
    viewBox: "0 0 512 512",
    svg: "<path fill=\"currentColor\" fill-rule=\"evenodd\" d=\"M511.226 478.951c4.523-15.116-11.31-44.064-33.636-77.425c-58.472-84.53-166.298-129.453-224.974-121.029l.357-2.313c19.638-23.57 40.077-49.711 60.693-65.676c39.285 21.842 72.98 13.037 105.902-22.25c15.838-15.84 22.244-28.12 19.399-36.843c-4.807-14.418-16.373-21.359-34.707-21.178c-17.111.728-44.093 17.658-55.35 27.765c-40.404-18.156-69.242-28.836-86.685-31.862c-65.852-11.747-122.807 9.259-170.686 62.828c-25.808 29.368-37.554 46.455-35.062 51.441c2.104 2.822 8.543 2.164 15.306 1.246c16.233-4.654 53.98-17.528 53.93-25.276c.258-21.375 1.175-32.374 25.63-49.48c36.166-23.641 63.414-22.392 108.037 9.966c16.2 11.212 29.277 19.518 36.573 23.607c-30.831 25.767-57.063 53.15-76.441 82.473c-77.375 19.718-187.678 79.842-215.897 150.399c-4.147 10.296-5.095 15.427-.89 17.976c43.981 18.15 144.037-40.706 206.64-120.494c60.097-6.83 229.085 12.168 217.68 66.207c-4.913 11.571-4.802 13.829-4.097 16.732c6.246 16.967 47.132 48.319 74.93 62.118c7.658 3.38 12.103 3.738 13.348 1.068M370.978 167.117c-3.715-2.432 18.803-13.31 35.243-16.017c16.48-2.593 24.896 4.407 18.863 10.325c-13.09 12.08-47.838 10.206-54.106 5.692M76.588 422.174c-20.278 11.09-38.95 19.1-45.741 8.187c-2.315-16.908 10.5-34.353 38.266-52.33c32.034-20.528 66.672-33.836 103.588-40.935l4.093.532c-27.154 32.638-62.155 62.862-100.206 84.546m43.607-239.925q-6.675 10.947-8.543 21.893c-1.246 5.874-2.85 9.966-4.984 12.283q-6.674 6.938-10.68 5.87c-1.779-.178-2.135-1.245-1.067-3.026c1.601-2.671 5.163-10.321 10.5-22.96c5.519-11.747 10.324-18.334 14.596-19.933c3.027-.891 3.027 1.067.178 5.873m103.767-50.193c17.263-.355 36.844 3.738 58.913 12.283c12.283 4.806 28.476 11.92 48.764 21.715c20.65 9.077 35.423 14.057 44.5 14.947c1.955 1.603 1.064 2.315-2.67 2.315c-16.728-.89-32.754-4.45-48.236-10.678l-43.958-20.467c-19.94-8.722-39.338-14.772-58.203-18.334c-1.425-.714-1.069-1.246.89-1.78m148.436 192.225c-24.025-11.925-51.255-20.111-81.691-24.917c-35.065-2.136-52.685-4.094-53.219-5.697c-.357-1.422 1.958-2.668 7.12-3.557c43.304-4.434 90.978 9.182 140.963 37.196c14.017 9.095 2.58 5.158-13.173-3.025m54.466 34.884c-3.379-3.739-4.27-4.983-3.025-4.093c6.05 3.916 12.283 9.967 18.863 18.334c9.793 12.102 12.818 22.248 9.438 30.61l-1.96 1.782c-1.601-.178-3.382-3.203-5.163-9.254c-3.477-16.164-3.18-20.895-18.153-37.379m22.25 63.363c-3.686-8.116.79-15.034 5.87-6.763l12.639 18.866c1.781 2.317 1.955 3.561.708 3.384c-5.09.035-14.84-7.683-19.216-15.487M270.419 52.497c-6.767 10.502-9.258 20.648-7.303 30.435c1.78 9.256 6.942 16.552 15.663 21.713c8.368 5.164 21.36 6.942 39.34 5.519c22.959-1.603 34.526-6.409 34.707-14.241c1.244-12.99-3.742-27.23-14.954-42.358c-12.103-16.197-25.095-23.673-39.16-22.07c-10.856 1.423-20.287 8.365-28.293 21.002m29.54 5.34c-3.837-3.13-2.43-8.864 1.78-11.214l7.477.534c3.026 1.958 5.16 4.273 6.232 7.299c2.928 8.62-9.946 7.12-15.49 3.381m33.817 37.376c1.961.534 2.67 1.427 2.496 2.317c-.354 1.6-3.742 2.667-9.967 3.199l-8.722-.532c-5.16-1.158.922-5.84 9.612-5.694z\" clip-rule=\"evenodd\"/>",
  },
  rhino: {
    label: "Rhino",
    viewBox: "0 0 24 24",
    svg: "<path fill=\"currentColor\" d=\"M6.823 3.103q-.15 0-.34.017c-.511.044-1.25.18-1.802.329a6.3 6.3 0 0 0-1.15.42c-.231.112-.33.178-.354.273c-.023.094.028.217.16.436s.346.533.535.961s.356.97.361 1.651c.006.68-.149 1.5-.245 1.962s-.133.568-.227.618s-.245.044-.525-.021c-.281-.065-.69-.187-1.1-.259s-.819-.093-1.122-.038c-.304.056-.504.189-.645.369c-.14.18-.224.406-.282.75A7 7 0 0 0 0 11.687c.005.317.047.49.136.584c.088.094.223.109.492.054s.672-.18 1.224-.215a6.3 6.3 0 0 1 1.94.202c.685.182 1.353.49 1.95.93c.598.438 1.127 1.007 1.566 1.593c.438.586.787 1.189 1.004 1.541c.217.353.304.455.372.42s.117-.207.145-.417a3 3 0 0 0-.02-.848a7.5 7.5 0 0 0-.32-1.365a5.6 5.6 0 0 0-.495-1.018c-.146-.247-.241-.408-.245-.51s.085-.148.51-.315c.424-.167 1.185-.457 1.958-.808s1.556-.764 2.042-1.106c.486-.341.674-.61.724-.937c.05-.326-.039-.71-.16-1.076a7 7 0 0 0-.529-1.193A14 14 0 0 0 11.28 5.6a9 9 0 0 0-1.1-1.236c-.282-.255-.421-.31-.51-.29s-.131.115-.168.47c-.037.356-.07.973-.144 1.559a7.5 7.5 0 0 1-.432 1.773a12.5 12.5 0 0 1-.99 1.982c-.388.64-.803 1.212-1.054 1.462c-.25.25-.336.18-.477.064l-.486-.4c-.15-.125-.253-.213-.273-.293s.045-.15.27-.448c.227-.299.615-.825.96-1.478a7.8 7.8 0 0 0 .796-2.282a10 10 0 0 0 .095-2.338c-.044-.564-.124-.77-.306-.896c-.137-.095-.332-.146-.638-.146m6.48 7.034h-.012c-.084.01-.192.112-.415.294a7 7 0 0 1-1.017.7c-.458.257-1.038.507-1.51.734c-.47.226-.831.429-1.004.712c-.172.283-.155.648.04.85c.194.204.566.246.883.259s.58-.002.826.087c.246.09.475.285.764.516c.288.23.637.498.925.561s.518-.079.766-.202c.249-.124.516-.23.888-.225c.371.005.847.12 1.318.37c.47.248.938.63 1.184.866c.247.236.272.327.245.362c-.028.036-.108.018-.304-.14c-.196-.157-.508-.454-.917-.688s-.916-.404-1.4-.391c-.482.013-.94.21-1.23.55s-.412.822-.546 1.164c-.133.341-.28.543-.47.617s-.424.02-.703-.099c-.28-.12-.604-.307-.874-.442c-.269-.136-.484-.22-.62-.353s-.195-.31-.203-.571c-.01-.26.032-.6.05-.853c.02-.25.018-.413-.038-.56a1.1 1.1 0 0 0-.232-.35c-.07-.07-.099-.075-.113-.058s-.012.058.01.158c.023.1.067.26.05.581c-.019.321-.098.803-.16 1.17s-.107.618-.02.808s.306.322.707.54c.4.22.982.527 1.518.855c.537.327 1.027.673 1.562 1.089c.534.415 1.112.9 1.5 1.238c.39.339.588.532.742.59c.154.059.264-.018.307-.138c.044-.12.023-.285-.014-.429a1.2 1.2 0 0 0-.24-.46a5 5 0 0 0-.68-.704c-.287-.243-.614-.463-.803-.614s-.242-.233-.212-.259s.14.004.302.108c.162.103.375.28.612.459c.237.178.499.356.733.584c.235.228.443.506.583.706c.14.201.214.324.294.372c.08.049.165.022.277-.05a3 3 0 0 0 .426-.355c.178-.169.398-.393.551-.633s.242-.496.299-.772s.08-.572.247-.862s.476-.574.994-1.025s1.244-1.07 1.891-1.664c.648-.595 1.216-1.165 1.696-1.802c.479-.638.87-1.342 1.067-1.743c.199-.4.205-.498.14-.526c-.063-.027-.198.015-.61.313c-.414.297-1.106.849-1.886 1.43c-.781.58-1.65 1.19-2.336 1.569c-.686.378-1.19.524-1.55.562c-.361.037-.58-.034-.724-.11c-.143-.077-.21-.158-.224-.241c-.013-.084.03-.17.135-.275s.277-.232.447-.392s.338-.354.468-.556s.22-.411.261-.592s.034-.333-.04-.376s-.215.023-.376.11c-.162.086-.343.192-.593.3a2.7 2.7 0 0 1-.92.235a1.63 1.63 0 0 1-1.088-.313c-.343-.26-.635-.71-.866-1.147s-.398-.865-.512-1.12c-.108-.242-.168-.33-.246-.33zm-2.215 4.075a.42.42 0 0 0-.294.115c-.094.086-.145.2-.034.338c.112.137.385.297.636.469c.252.172.481.357.666.42c.184.064.323.006.402-.096s.1-.247-.003-.404s-.327-.325-.564-.481c-.238-.157-.488-.302-.681-.346a.6.6 0 0 0-.128-.015m.252.208q.038 0 .083.01c.118.026.272.115.418.211s.283.2.333.289s.014.163-.048.216a.26.26 0 0 1-.247.053c-.1-.031-.216-.126-.36-.219c-.145-.093-.319-.184-.387-.268s-.031-.162.029-.218a.26.26 0 0 1 .18-.074zm4.778 3.728c.211-.008.42.06.602.24c.183.178.34.467.383.732s-.03.505-.125.692a1.6 1.6 0 0 1-.289.397c-.074.074-.109.095-.14.095h-.003c-.033-.001-.062-.023-.208-.171a7 7 0 0 1-.573-.642c-.165-.22-.232-.383-.263-.568c-.032-.185-.027-.39.082-.536s.323-.23.534-.239m.093 1.111a.26.26 0 0 0-.153.046c-.058.041-.105.113-.093.185c.012.073.085.146.174.255s.195.255.264.335c.068.08.1.093.127.091c.029-.002.054-.018.086-.048a.35.35 0 0 0 .094-.157a.5.5 0 0 0 .002-.316a.67.67 0 0 0-.218-.282a.48.48 0 0 0-.283-.109\"/>",
  },
  sketchup: {
    label: "SketchUp",
    viewBox: "0 0 24 24",
    svg: "<path fill=\"currentColor\" d=\"m.968 9.027l7.717 4.428l-.006 1.32l-4.39-2.518l-2.763 1.57l7.148 4.12l.005 1.27l-7.658-4.405c.02.516.488 2.106 1.383 3.337c.91 1.247 1.946 1.776 1.946 1.776L11.428 24V11.849L.975 5.846zm22.064-3.8L15.22.723S13.982 0 12.008 0C9.952 0 8.76.746 8.76.746l-7.236 4.14l11.009 6.328V24l7.245-4.136s1.295-.715 2.279-2.414c.867-1.496.975-2.943.975-2.943zM11.251 7.308s1.615-.298 2.98.49l2.171 1.25s.003 1.097.003 2.736c0 1.313-1.112 2.674-1.112 2.674l.002-4.816zm6.402 10.562l-2.358 1.353v-1.269l1.835-1.05c1.748-1.26 2.037-3.117 2.037-3.761l-.007-5.705l-5.006-2.881s-.76-.499-2.129-.499c-1.367 0-2.113.461-2.113.461L8.154 5.53l-1.11-.641L9.473 3.5s.95-.527 2.544-.527c1.462 0 2.6.571 2.6.571L20.27 6.81l-.007 6.226c.04.957-.406 3.296-2.61 4.835z\"/>",
  },
  unreal: {
    label: "Unreal Engine",
    viewBox: "0 0 24 24",
    svg: "<path fill=\"currentColor\" d=\"M12 0a12 12 0 1 0 12 12A12 12 0 0 0 12 0m0 23.52A11.52 11.52 0 1 1 23.52 12A11.52 11.52 0 0 1 12 23.52m7.13-9.791c-.206.997-1.126 3.557-4.06 4.942l-1.179-1.325l-1.988 2a7.34 7.34 0 0 1-5.804-2.978a3 3 0 0 0 .65.123c.326.006.678-.114.678-.66v-5.394a.89.89 0 0 0-1.116-.89c-.92.212-1.656 2.509-1.656 2.509a7.3 7.3 0 0 1 2.528-5.597a7.4 7.4 0 0 1 3.73-1.721c-1.006.573-1.57 1.507-1.57 2.29c0 1.262.76 1.109.984.923v7.28a1.2 1.2 0 0 0 .148.256a1.08 1.08 0 0 0 .88.445c.76 0 1.747-.868 1.747-.868V9.172c0-.6-.452-1.324-.905-1.572c0 0 .838-.149 1.484.346a6 6 0 0 1 .387-.425c1.508-1.48 2.929-1.902 4.112-2.112c0 0-2.151 1.69-2.151 3.96c0 1.687.043 5.801.043 5.801c.799.771 1.986-.342 3.059-1.441Z\"/>",
  },
};

function normalizeDccKey(raw) {
  const s = String(raw || "").trim().toLowerCase();
  if (!s) return "";
  if (s.includes("maya")) return "maya";
  if (s.includes("blender")) return "blender";
  if (s.includes("max")) return "3dsmax";
  if (s.includes("houdini")) return "houdini";
  if (s.includes("cinema") || s.includes("c4d")) return "cinema4d";
  if (s.includes("zbrush")) return "zbrush";
  if (s.includes("rhino")) return "rhino";
  if (s.includes("sketchup")) return "sketchup";
  if (s.includes("unreal")) return "unreal";
  return "";
}

function dccWatermark(rawDcc, options = {}) {
  const key = normalizeDccKey(rawDcc);
  const spec = DCC_MARKS[key];
  if (!spec) return null;
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("viewBox", spec.viewBox || "0 0 24 24");
  svg.setAttribute("fill", "currentColor");
  svg.setAttribute("aria-hidden", "true");
  svg.innerHTML = spec.svg;
  const cls = options.inline ? "af-dcc-inline" : "af-dcc-mark";
  const wrap = node("span", cls, svg, options.withLabel ? node("span", "", spec.label) : null);
  wrap.dataset.dcc = key;
  if (options.tip !== false) wrap.dataset.tooltip = `由 ${spec.label} 导出`;
  return wrap;
}

function icon(name, className = "") {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("fill", "none");
  svg.setAttribute("stroke", "currentColor");
  svg.setAttribute("stroke-width", name === "chev" ? "2" : "1.7");
  svg.setAttribute("stroke-linecap", "round");
  svg.setAttribute("stroke-linejoin", "round");
  svg.setAttribute("aria-hidden", "true");
  if (className) svg.setAttribute("class", className);
  svg.innerHTML = ICONS[name] || "";
  return svg;
}

function node(tag, className = "", ...children) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  for (const item of children.flat(2)) {
    if (item !== null && item !== undefined && item !== false && item !== "") element.append(item);
  }
  return element;
}

function dot(tone = "") {
  return node("span", tone ? `status-dot ${tone}` : "status-dot");
}

function pill(text, tone = "", withDot = false) {
  const cls = tone ? `pill ${tone}` : "pill";
  return node("span", cls, withDot ? dot(tone) : null, text);
}

function fold(title, body, options = {}) {
  const headLeft = node("span", "fold-head-left",
    options.dot ? dot(options.dot) : (options.icon ? icon(options.icon) : null),
    title);
  const headRight = node("span", "fold-head-right",
    options.badge ? node("span", "card-sub", options.badge) : null,
    icon("chev", "fold-chev"));
  const cls = options.sub ? "af-fold sub-fold" : "af-fold";
  const details = node("details", cls, node("summary", "", headLeft, headRight), node("div", "fold-body", body));
  details.open = !!options.open;
  if (options.onToggle) details.addEventListener("toggle", () => options.onToggle(details.open));
  return details;
}

function switchControl(labelText, checked, onChange, tip = "") {
  const input = node("input");
  input.type = "checkbox";
  input.checked = !!checked;
  input.addEventListener("change", () => onChange(input.checked));
  const toggle = node("span", "switch", input, node("span", "switch-track"));
  const wrap = node("label", "switch-label", toggle, node("span", "", labelText));
  if (tip) wrap.dataset.tooltip = tip;
  return wrap;
}

function button(label, onClick, className = "btn-subtle", title = "") {
  const element = node("button", className, label);
  element.type = "button";
  if (title) element.dataset.tooltip = title;
  element.addEventListener("click", onClick);
  return element;
}

function setStatus(message, tone = "online") {
  if (message !== undefined && message !== null) feedback.textContent = message || "就绪";
  statusDot.className = "status-dot" + (tone ? " " + tone : "");
}

function updateConnection(isOnline, isBusy = false) {
  connected = isOnline;
  const ver = state.meta?.engine_version ? `UE ${state.meta.engine_version}` : "UE";
  if (!isOnline) {
    connDot.className = "status-dot error";
    connText.textContent = "未连接";
  } else if (isBusy) {
    connDot.className = "status-dot cyan";
    connText.textContent = `${ver} · 处理中`;
  } else {
    connDot.className = "status-dot online";
    connText.textContent = `${ver} · 已连接`;
  }
}

function updateMetaUI(meta) {
  if (!meta) return;
  state.meta = meta;
  const verText = `v${meta.version || "0.3.0"}`;
  versionPill.textContent = verText;
  const elVer = document.querySelector("#metaVersion");
  const elEng = document.querySelector("#metaEngine");
  const elDev = document.querySelector("#metaDeveloper");
  const elLic = document.querySelector("#metaLicense");
  const elAutoMin = document.querySelector("#prefAutoMinimize");
  if (elVer) elVer.textContent = `DCC AssetForge ${verText}`;
  if (elEng) elEng.textContent = meta.engine_version ? `Unreal Engine ${meta.engine_version}` : "Unreal Editor";
  if (elDev) elDev.textContent = meta.developer || "卓雨 (Elviszhuoyu)";
  if (elLic) elLic.textContent = meta.license || "MIT License · 品牌图标另行授权";
  if (elAutoMin && meta.prefs && typeof meta.prefs.lookdev_auto_minimize === "boolean") {
    elAutoMin.checked = meta.prefs.lookdev_auto_minimize;
  }
}

/* Global floating dark charcoal tooltip (clamped to viewport) */
let tipTarget = null;
function showTooltip(target) {
  const text = target?.dataset?.tooltip;
  if (!text) return hideTooltip();
  tipTarget = target;
  darkTooltip.textContent = text;
  darkTooltip.style.left = "0px";
  darkTooltip.style.top = "0px";
  darkTooltip.classList.add("show");
  const rect = target.getBoundingClientRect();
  const tipRect = darkTooltip.getBoundingClientRect();
  const pad = 10;
  let left = rect.left + rect.width / 2 - tipRect.width / 2;
  left = Math.max(pad, Math.min(left, window.innerWidth - tipRect.width - pad));
  let top = rect.top - tipRect.height - 8;
  if (top < pad) top = rect.bottom + 8;
  top = Math.max(pad, Math.min(top, window.innerHeight - tipRect.height - pad));
  darkTooltip.style.left = `${Math.round(left)}px`;
  darkTooltip.style.top = `${Math.round(top)}px`;
}
function hideTooltip() {
  tipTarget = null;
  darkTooltip.classList.remove("show");
}
document.addEventListener("mouseover", event => {
  const target = event.target?.closest?.("[data-tooltip]");
  if (target) showTooltip(target);
  else if (tipTarget) hideTooltip();
});
document.addEventListener("mouseout", event => {
  if (tipTarget && !tipTarget.contains(event.relatedTarget)) hideTooltip();
});
document.addEventListener("focusin", event => {
  const target = event.target?.closest?.("[data-tooltip]");
  if (target) showTooltip(target);
});
document.addEventListener("focusout", hideTooltip);
document.addEventListener("scroll", hideTooltip, true);
window.addEventListener("blur", hideTooltip);
window.addEventListener("resize", hideTooltip);

/* Settings & About Modal */
function openSettings() {
  settingsModal.hidden = false;
  request("ui.meta");
}
function closeSettings() {
  settingsModal.hidden = true;
}
document.querySelector("#btnSettings")?.addEventListener("click", openSettings);
versionPill?.addEventListener("click", openSettings);
document.querySelector("#btnCloseSettings")?.addEventListener("click", closeSettings);
settingsModal?.addEventListener("click", event => {
  if (event.target === settingsModal) closeSettings();
});
document.addEventListener("keydown", event => {
  if (event.key === "Escape") {
    if (activeOverlay) closeOverlays();
    else if (!settingsModal.hidden) closeSettings();
  }
});
document.querySelector("#btnOpenLogs")?.addEventListener("click", () => request("ui.open_folder", {target: "logs"}));
document.querySelector("#btnOpenReports")?.addEventListener("click", () => request("ui.open_folder", {target: "reports"}));
document.querySelector("#prefAutoMinimize")?.addEventListener("change", event => {
  request("ui.set_prefs", {lookdev_auto_minimize: Boolean(event.target.checked)});
});
document.querySelector("#btnOpenReleases")?.addEventListener("click", () => request("ui.open_url", {target: "releases"}));
document.querySelector("#btnOpenProject")?.addEventListener("click", () => request("ui.open_url", {target: "project"}));
document.querySelector("#btnOpenAuthor")?.addEventListener("click", () => request("ui.open_url", {target: "author"}));

/* Custom Neutral-Charcoal Popover / Dropdown / ContextMenu / Swatch Engine (Zero Native OS Popups) */
let activeOverlay = null;

function closeOverlays() {
  if (!activeOverlay) return;
  const {el, anchor, cleanup} = activeOverlay;
  activeOverlay = null;
  if (anchor) anchor.setAttribute("aria-expanded", "false");
  if (cleanup) cleanup();
  el.remove();
}

function positionOverlay(el, rect, alignRight = false) {
  const pad = 8;
  el.style.left = "0px";
  el.style.top = "0px";
  const box = el.getBoundingClientRect();
  let left = alignRight ? rect.right - box.width : rect.left;
  left = Math.max(pad, Math.min(left, window.innerWidth - box.width - pad));
  let top = rect.bottom + 5;
  if (top + box.height > window.innerHeight - pad && rect.top - box.height - 5 >= pad) {
    top = rect.top - box.height - 5;
  } else if (top + box.height > window.innerHeight - pad) {
    top = Math.max(pad, window.innerHeight - box.height - pad);
  }
  el.style.left = `${Math.round(left)}px`;
  el.style.top = `${Math.round(top)}px`;
}

function openPopover(anchor, contentEl, options = {}) {
  const sameAnchor = activeOverlay && activeOverlay.anchor === anchor;
  closeOverlays();
  if (sameAnchor && !options.forceOpen) return null;
  hideTooltip();
  const pop = node("div", "af-popover", contentEl);
  if (options.minWidth) pop.style.minWidth = `${options.minWidth}px`;
  document.body.append(pop);
  const rect = options.point
    ? {left: options.point.x, right: options.point.x, top: options.point.y, bottom: options.point.y}
    : anchor.getBoundingClientRect();
  if (anchor && !options.point && !options.minWidth) {
    pop.style.minWidth = `${Math.max(180, Math.round(rect.width))}px`;
  }
  positionOverlay(pop, rect, !!options.alignRight);
  if (anchor) anchor.setAttribute("aria-expanded", "true");
  const onDown = event => {
    if (!pop.contains(event.target) && (!anchor || !anchor.contains(event.target))) closeOverlays();
  };
  const onResize = () => closeOverlays();
  const onScroll = event => {
    if (!pop.contains(event.target)) closeOverlays();
  };
  setTimeout(() => {
    document.addEventListener("mousedown", onDown, true);
    window.addEventListener("resize", onResize);
    document.addEventListener("scroll", onScroll, true);
  }, 0);
  activeOverlay = {
    el: pop,
    anchor: options.point ? null : anchor,
    cleanup() {
      document.removeEventListener("mousedown", onDown, true);
      window.removeEventListener("resize", onResize);
      document.removeEventListener("scroll", onScroll, true);
    },
  };
  return pop;
}

function dropdown(rawOptions, value, onChange, config = {}) {
  const options = (rawOptions || []).map(item => Array.isArray(item)
    ? {value: String(item[0]), label: String(item[1])}
    : {
        value: String(item.value ?? item.id ?? ""),
        label: String(item.label ?? item.name ?? ""),
        sub: item.sub ? String(item.sub) : "",
        color: item.color || "",
        badge: item.badge || "",
        disabled: !!item.disabled,
      });
  const current = options.find(opt => opt.value === String(value ?? ""));
  const triggerText = current ? current.label : (config.placeholder || "请选择…");
  const trigger = node("button", "af-select-trigger" + (config.compact ? " compact" : ""),
    node("span", "af-select-trigger-main",
      current?.color ? (() => { const d = node("span", "af-tag-dot"); d.style.background = current.color; return d; })() : (config.icon ? icon(config.icon) : null),
      node("span", "af-select-trigger-label" + (current ? "" : " placeholder"), triggerText)),
    icon("chev", "af-select-chev"));
  trigger.type = "button";
  trigger.setAttribute("aria-haspopup", "listbox");
  trigger.setAttribute("aria-expanded", "false");
  if (config.title) trigger.dataset.tooltip = config.title;
  trigger.addEventListener("click", () => {
    const wrap = node("div", "af-popover-wrap");
    const list = node("div", "af-popover-list");
    let query = "";
    const drawItems = () => {
      const needle = query.trim().toLowerCase();
      const filtered = needle
        ? options.filter(opt => `${opt.label} ${opt.sub} ${opt.badge}`.toLowerCase().includes(needle))
        : options;
      list.replaceChildren(...filtered.map(opt => {
        const selected = opt.value === String(value ?? "");
        const dotEl = opt.color ? (() => { const d = node("span", "af-tag-dot"); d.style.background = opt.color; return d; })() : null;
        const text = node("span", "af-pop-item-text",
          node("span", "af-pop-title", opt.label),
          opt.sub ? node("span", "af-pop-sub", opt.sub) : null);
        const btnEl = node("button", "af-pop-item",
          node("span", "af-pop-item-body", dotEl, text),
          opt.badge ? pill(opt.badge, selected ? "cyan" : "") : null,
          selected ? icon("check", "af-pop-check") : null);
        btnEl.type = "button";
        btnEl.disabled = opt.disabled;
        btnEl.setAttribute("role", "option");
        btnEl.setAttribute("aria-selected", String(selected));
        btnEl.addEventListener("click", () => {
          closeOverlays();
          if (opt.value !== String(value ?? "")) onChange(opt.value, opt);
        });
        return btnEl;
      }));
      if (!filtered.length) list.replaceChildren(node("div", "af-empty-copy", "没有匹配的选项"));
    };
    if (config.searchable || options.length >= 8) {
      const searchInput = node("input");
      searchInput.type = "search";
      searchInput.placeholder = config.searchPlaceholder || "搜索选项…";
      searchInput.addEventListener("input", () => { query = searchInput.value; drawItems(); });
      wrap.append(node("div", "af-popover-search", searchInput));
      setTimeout(() => searchInput.focus(), 0);
    }
    drawItems();
    wrap.append(list);
    if (config.footerAction) {
      const footBtn = node("button", "af-pop-item",
        node("span", "af-pop-item-body", icon("plus"), node("span", "af-pop-title", config.footerAction.label)));
      footBtn.type = "button";
      footBtn.addEventListener("click", () => {
        closeOverlays();
        config.footerAction.onClick(trigger);
      });
      wrap.append(node("div", "af-pop-footer", footBtn));
    }
    openPopover(trigger, wrap, {minWidth: config.minWidth, alignRight: config.alignRight});
  });
  return trigger;
}

function contextMenu(x, y, sections) {
  const list = node("div", "af-popover-list");
  let first = true;
  for (const section of sections) {
    if (!section?.items?.length) continue;
    if (!first) list.append(node("div", "af-pop-sep"));
    first = false;
    if (section.title) list.append(node("div", "af-pop-section-label", section.title));
    for (const item of section.items) {
      const dotEl = item.color ? (() => { const d = node("span", "af-tag-dot"); d.style.background = item.color; return d; })() : null;
      const btnEl = node("button", "af-pop-item" + (item.danger ? " danger" : ""),
        node("span", "af-pop-item-body",
          dotEl || (item.icon ? icon(item.icon) : null),
          node("span", "af-pop-title", item.label)),
        item.checked ? icon("check", "af-pop-check") : null);
      btnEl.type = "button";
      btnEl.disabled = !!item.disabled;
      btnEl.addEventListener("click", () => {
        closeOverlays();
        item.onClick();
      });
      list.append(btnEl);
    }
  }
  if (!list.childElementCount) return;
  openPopover(null, list, {point: {x, y}, minWidth: 196});
}

function colorSwatches(selectedHex, onSelect) {
  let active = String(selectedHex || TAG_COLORS[0]).toUpperCase();
  const grid = node("div", "af-swatch-grid");
  const buttons = TAG_COLORS.map(hex => {
    const b = node("button", "af-swatch-btn");
    b.type = "button";
    b.style.background = hex;
    b.dataset.tooltip = hex;
    b.setAttribute("aria-pressed", String(hex.toUpperCase() === active));
    b.addEventListener("click", () => {
      active = hex.toUpperCase();
      buttons.forEach(item => item.setAttribute("aria-pressed", String(item === b)));
      onSelect(active);
    });
    return b;
  });
  grid.append(...buttons);
  return grid;
}

function tagPill(tag, options = {}) {
  const dotEl = node("span", "af-tag-dot");
  dotEl.style.background = tag.color || "#2DD4BF";
  const el = node("span", "af-tag-pill" + (options.clickable ? " clickable" : "") + (options.active ? " active" : ""),
    dotEl, node("span", "af-tag-pill-text", tag.name));
  el.style.setProperty("--tag-color", tag.color || "#2DD4BF");
  if (tag.color && !options.active) {
    el.style.borderColor = `${tag.color}44`;
    el.style.background = `${tag.color}16`;
  }
  if (options.title) el.dataset.tooltip = options.title;
  if (options.onClick) el.addEventListener("click", options.onClick);
  if (options.onRemove) {
    const xBtn = node("button", "af-tag-pill-x", icon("x"));
    xBtn.type = "button";
    xBtn.dataset.tooltip = `移除标签「${tag.name}」`;
    xBtn.addEventListener("click", event => {
      event.stopPropagation();
      options.onRemove();
    });
    el.append(xBtn);
  }
  return el;
}

function lookdevIcon() {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("class", "lookdev-mark");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("shape-rendering", "geometricPrecision");
  const parts = [
    ["path", {d: "M19.8 10.6A8 8 0 1 1 13.4 4.2", fill: "none", stroke: "#E6E6E6", "stroke-width": "2.1", "stroke-linecap": "round"}],
    ["path", {d: "M12 7.5A4.5 4.5 0 0 0 12 16.5Z", fill: "#9E9E9E"}],
    ["path", {d: "M12 7.5A4.5 4.5 0 0 1 12 16.5Z", fill: "#4A4A4A"}],
    ["circle", {cx: "17.7", cy: "6.3", r: "2.3", fill: "#2DD4BF"}],
  ];
  for (const [tag, attrs] of parts) {
    const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
    svg.append(el);
  }
  return svg;
}

function lookdevBanner(outcome, assetName = "", onRetry = null) {
  if (!outcome || !outcome.status || ["idle", "ready"].includes(outcome.status)) return null;
  const st = outcome.status;
  if (st === "opening") {
    const d = dot("cyan");
    d.classList.add("pulse");
    return node("div", "lookdev-banner opening",
      node("div", "lookdev-banner-body",
        node("div", "lookdev-banner-title", d, "正在打开 LookDevSuite 18% 标准棚并居中取景…"),
        node("p", "quiet", "模型摆位与面板连接完成后，悬浮工作台将自动最小化让出视口。")));
  }
  if (st === "sent") {
    return node("div", "lookdev-banner sent",
      node("div", "lookdev-banner-body",
        node("div", "lookdev-banner-title", dot("online"), "已送入 LookDevSuite 18% 标准棚",
          assetName ? pill(assetName, "ok") : null),
        node("p", "quiet", "棚内模型、材质与取景已核对就绪。请切换到 UE 视口旋转查看色彩与光照表现。")),
      node("div", "btn-row",
        button("最小化去查看视口", () => request("ui.minimize"), "btn-subtle compact",
          "最小化悬浮的 AssetForge 工作台窗口，立即露出后方 UE 标准棚视口")));
  }
  const danger = ["failed", "material_mismatch", "load_failed", "spawn_failed", "studio_map_missing", "asset_not_found"].includes(st);
  const tone = danger ? "danger" : "warn";
  const canRetry = ["panel_failed", "panel_timeout", "framing_failed"].includes(st) && typeof onRetry === "function";
  return node("div", `lookdev-banner ${tone}`,
    node("div", "lookdev-banner-body",
      node("div", "lookdev-banner-title", dot(tone), outcome.message || "LookDevSuite 状态提醒")),
    canRetry ? node("div", "btn-row", button("重试打开面板", onRetry, "btn-subtle compact")) : null);
}

function checkBox(checked, onToggle, title = "") {
  const ctl = node("button", "af-check" + (checked ? " checked" : ""), checked ? icon("check") : null);
  ctl.type = "button";
  ctl.setAttribute("role", "checkbox");
  ctl.setAttribute("aria-checked", String(!!checked));
  if (title) ctl.dataset.tooltip = title;
  ctl.addEventListener("click", e => {
    e.stopPropagation();
    onToggle(!checked);
  });
  return ctl;
}

function confirmModal(title, message, confirmLabel, onConfirm, options = {}) {
  closeOverlays();
  const existing = document.querySelector("#afConfirmMask");
  if (existing) existing.remove();
  const mask = node("div", "modal-mask");
  mask.id = "afConfirmMask";
  const close = () => {
    document.removeEventListener("keydown", onEsc);
    mask.remove();
  };
  const onEsc = e => { if (e.key === "Escape") close(); };
  document.addEventListener("keydown", onEsc);
  mask.addEventListener("click", e => { if (e.target === mask) close(); });

  const detailList = (options.details || []).length
    ? node("ul", "af-confirm-list", (options.details || []).slice(0, 8).map(line => node("li", "", line)),
        (options.details || []).length > 8 ? node("li", "quiet", `… 另有 ${(options.details || []).length - 8} 项`) : null)
    : null;
  const confirmBtn = button(confirmLabel || "确认", () => {
    close();
    onConfirm();
  }, options.danger ? "btn-danger compact" : "btn-hero compact");
  const cancelBtn = button("取消", close, "btn-subtle compact");
  const panel = node("div", "modal-panel af-confirm-panel",
    node("div", "modal-head",
      node("div", "modal-title",
        dot(options.danger ? "danger" : "warn"),
        node("span", "", title)),
      button(icon("x"), close, "icon-btn")),
    node("p", "quiet", message),
    detailList,
    options.note ? node("p", "micro-note", options.note) : null,
    node("div", "af-pop-form-actions", cancelBtn, confirmBtn));
  mask.append(panel);
  document.body.append(mask);
  setTimeout(() => cancelBtn.focus(), 0);
}

window.assetForgeUI = {
  icon, node, dot, pill, fold, switchControl, button, setStatus,
  dropdown, openPopover, closeOverlays, contextMenu, colorSwatches, tagPill, TAG_COLORS,
  dccWatermark, normalizeDccKey, lookdevIcon, lookdevBanner, checkBox, confirmModal,
};

/* ======================== Disk Import Page ======================== */
const PRESET_LABELS = {
  Props_Opaque_PainterUE_ARM: "不透明道具 · Painter ARM",
  Props_Opaque_PBR: "不透明道具 · PBR ORM",
  Props_Masked_PainterUE_ARM: "镂空道具 · Painter ARM",
  Props_Translucent_PainterUE_ARM: "透明道具 · Painter ARM",
  Environment_Opaque_PainterUE_ARM: "不透明场景 · Painter ARM",
  Environment_Masked_PainterUE_ARM: "镂空场景 · Painter ARM",
  Character_Basic_PainterUE_ARM: "角色材质 · Painter ARM",
  Emissive_Surface_PainterUE: "自发光表面 · Painter",
};

function diskButton(label, action, params = {}, className = "btn-subtle", title = "") {
  return button(label, () => request("disk." + action, params), className, title);
}

function field(labelText, value, onChange, options = {}) {
  const input = node("input", "input-well");
  input.type = "text";
  input.value = value ?? "";
  input.maxLength = options.maxLength || 64;
  input.autocomplete = "off";
  input.spellcheck = false;
  if (options.key) input.dataset.focusKey = options.key;
  let delay;
  const commit = () => {
    clearTimeout(delay);
    if (input.value !== (value ?? "")) onChange(input.value);
  };
  input.addEventListener("change", commit);
  if (options.live) {
    input.addEventListener("input", () => {
      clearTimeout(delay);
      delay = setTimeout(commit, 280);
    });
  }
  input.addEventListener("keydown", event => {
    if (event.key === "Enter") {
      event.preventDefault();
      commit();
    }
  });
  return node("label", "field " + (options.className || ""), node("span", "label", labelText), input);
}

function segmentedChoice(labelText, options, selected, update) {
  if (!options.length) return null;
  const buttons = options.map(option => {
    const ctl = node("button", "seg-btn", option.label);
    ctl.type = "button";
    ctl.setAttribute("aria-pressed", String(option.value === selected));
    ctl.addEventListener("click", () => update(option.value));
    return ctl;
  });
  return node("div", "flow", labelText ? node("span", "label", labelText) : null, node("div", "seg-group", buttons));
}

function acceptDrop(zone) {
  zone.addEventListener("dragover", event => {
    if (event.dataTransfer.types.includes("Files")) {
      event.preventDefault();
      zone.classList.add("active");
      event.dataTransfer.dropEffect = "copy";
    }
  });
  zone.addEventListener("dragleave", () => zone.classList.remove("active"));
  zone.addEventListener("drop", event => {
    event.preventDefault();
    zone.classList.remove("active");
    const files = [...event.dataTransfer.files];
    if (!files.length || pending) return;
    const paths = files.map(file => file.path || "");
    if (paths.every(path => /^[a-z]:[\\/]/i.test(path))) request("disk.drop", {paths});
    else setStatus("当前编辑器未传回拖入文件的原始路径，请使用「选择文件夹」或「选择文件」。", "warn");
  });
}

function presetsCard(disk, compact = false) {
  const preset = disk.preset || {};
  const options = (preset.options || []).map(value => ({value, label: PRESET_LABELS[value] || value.replaceAll("_", " ")}));
  const activeName = PRESET_LABELS[preset.name] || preset.name || "默认规范";
  const depthText = preset.color_16 === "error" ? "16 位拦截" : "16 位提醒";
  const material = segmentedChoice("贴图与材质", options, preset.name,
    value => request("disk.set_preset", {name: value}));
  const depth = segmentedChoice("高位深颜色图", [{value: "warning", label: "16 位提醒"}, {value: "error", label: "16 位拦截"}],
    preset.color_16, value => request("disk.set_preset", {color_16: value}));
  const body = node("div", "col-stack",
    node("p", "quiet", "底色 8 位 sRGB · 组合图 8 位线性 · 法线 8/16 位 · 高度 16 位线性"),
    material, depth);
  return fold("规范预设", body, {icon: "sliders", badge: `${activeName} · ${depthText}`, sub: compact});
}

function diskMeshOptionsCard(disk, compact = false) {
  const groups = disk.mesh_option_groups || [];
  if (!groups.length) return null;
  const current = disk.mesh_options || {};
  let totalCount = 0;
  let changedCount = 0;
  for (const [, fields] of groups) {
    for (const [key, , def] of fields) {
      totalCount += 1;
      const val = current[key] ?? def;
      if (JSON.stringify(val) !== JSON.stringify(def)) changedCount += 1;
    }
  }
  const updateOption = (key, value) => request("disk.set_mesh_options", {options: {[key]: value}});
  const body = node("div", "col-stack",
    node("div", "bar-between",
      node("span", "quiet", `对齐 UE 静态网格导入配置（共 ${totalCount} 项，材质绑定由上方模式控制）`),
      diskButton("恢复默认选项", "reset_mesh_options", {}, "btn-subtle compact")));
  if (changedCount === 0) body.querySelector("button").disabled = true;

  for (const [title, fields] of groups) {
    const grid = node("div", "af-field-grid");
    for (const [key, label, def, minimum, maximum] of fields) {
      if (key === "vertex_override_color" && (current.vertex_color_import_option || "replace") !== "override") continue;
      const value = current[key] ?? def;
      if (typeof def === "boolean") {
        grid.append(switchControl(label, Boolean(value), checked => updateOption(key, checked)));
      } else if (typeof def === "string") {
        const entries = Object.entries(minimum || {}).map(([id, text]) => ({value: id, label: text}));
        const dd = dropdown(entries, value, next => updateOption(key, next));
        grid.append(node("label", "field", node("span", "label", label), dd));
      } else if (Array.isArray(def)) {
        const vec = Array.isArray(value) ? [...value] : [...def];
        const boxes = vec.map((num, idx) => {
          const box = node("input", "input-well");
          box.type = "number";
          box.value = num;
          box.step = maximum === 1 ? "0.05" : "1";
          box.min = String(minimum);
          box.max = String(maximum);
          box.addEventListener("change", () => {
            const parsed = Number(box.value);
            if (Number.isFinite(parsed)) {
              const next = [...vec];
              next[idx] = parsed;
              updateOption(key, next);
            }
          });
          return box;
        });
        grid.append(node("label", "field", node("span", "label", label), node("div", "af-vector", boxes)));
      } else {
        const box = node("input", "input-well");
        box.type = "number";
        box.value = value;
        box.step = "0.1";
        box.min = String(minimum);
        box.max = String(maximum);
        box.addEventListener("change", () => {
          const parsed = Number(box.value);
          if (Number.isFinite(parsed)) updateOption(key, parsed);
        });
        grid.append(node("label", "field", node("span", "label", label), box));
      }
    }
    body.append(node("div", "af-option-group", node("div", "af-option-group-title", title), grid));
  }
  const badge = changedCount > 0 ? `已调整 ${changedCount} / ${totalCount} 项` : `UE 默认策略 · ${totalCount} 项`;
  return fold("静态网格导入选项", body, {icon: "sliders", badge, sub: compact});
}

function openNewUeSubdirPopover(anchor, parentPath) {
  const input = node("input", "input-well");
  input.type = "text";
  input.placeholder = "例如 Props 或 Props/Weapons";
  input.autocomplete = "off";
  input.spellcheck = false;
  const submit = () => {
    const val = input.value.trim();
    if (!val) return;
    closeOverlays();
    request("disk.create_ue_subdir", {name: val});
  };
  input.addEventListener("keydown", e => {
    if (e.key === "Enter") { e.preventDefault(); submit(); }
  });
  const okBtn = button("确认", submit, "btn-hero compact");
  const cancelBtn = button("取消", closeOverlays, "btn-ghost");
  const body = node("div", "af-pop-form",
    node("div", "af-pop-form-title", "新建 UE 子目录"),
    node("div", "af-pop-sub", `将在 ${parentPath || "/Game"} 下创建`),
    input,
    node("div", "af-pop-form-actions", cancelBtn, okBtn));
  openPopover(anchor, body, {minWidth: 260, alignRight: true});
  setTimeout(() => input.focus(), 0);
}

function issueRow(issue) {
  const tone = issue.blocking ? "danger" : "warn";
  const actions = [];
  const params = {id: issue.file_id};
  if (issue.action === "set_role") {
    actions.push(segmentedChoice("贴图用途", issue.role_options || [], "", value =>
      request("disk.set_role", {...params, role: value})));
  } else if (issue.action === "set_encoding") {
    actions.push(
      diskButton("按 sRGB 读取", "set_encoding", {...params, encoding: "srgb"}, "btn-subtle compact"),
      diskButton("按线性读取", "set_encoding", {...params, encoding: "linear"}, "btn-subtle compact")
    );
  } else if (issue.action === "confirm_channels") {
    actions.push(diskButton(issue.action_label || "确认组合通道", "confirm_channels", params, "btn-subtle compact"));
  } else if (issue.action === "set_name") {
    actions.push(diskButton("使用建议名称", "set_name", {...params, name: issue.suggested_name}, "btn-subtle compact"));
  } else if (issue.action === "remove_file") {
    actions.push(diskButton("移除此文件", "remove_file", params, "btn-ghost"));
  } else if (issue.action === "set_slot_texture_set" && issue.slot) {
    actions.push(
      diskButton(
        node("span", "flow", icon("file"), `选择「${issue.slot}」贴图组（可多选）`),
        "select_slot_files", {slot: issue.slot}, "btn-subtle compact",
        `多选 PNG / TGA 贴图（底色 / 法线 / ORM）直接指认到「${issue.slot}」槽`
      ),
      diskButton(
        "从目录导入该槽", "select_slot_folder", {slot: issue.slot}, "btn-ghost",
        `选择包含「${issue.slot}」贴图的目录（系统目录框不显示文件）`
      )
    );
  } else if (issue.action === "set_naming") {
    if (issue.empty_target_dir) {
      actions.push(diskButton(
        "清理空目录并使用此路径", "remove_empty_target", {}, "btn-hero compact",
        "仅当目录完全为空且无资产时移除空文件夹，随后可直接导入"
      ));
    }
    if (issue.suggested_main) {
      actions.push(diskButton(
        `改用新名称「${issue.suggested_main}」`, "set_naming", {main_name: issue.suggested_main}, "btn-subtle compact",
        `自动使用未占用的名称 ${issue.suggested_main}`
      ));
    }
    actions.push(diskButton(
      node("span", "flow", icon("folder"), "同步内容浏览器目录"),
      "sync_content_browser_dir", {}, "btn-subtle compact",
      "使用 UE 内容浏览器当前选中的文件夹"
    ));
  }
  return node("div", `diag-card ${tone}`,
    node("div", "bar-between",
      node("span", "sub-title", issue.name || (issue.blocking ? "请先处理" : "提醒")),
      pill(issue.blocking ? "阻断" : "提醒", tone)),
    node("p", "quiet", issue.message || ""),
    actions.length ? node("div", "btn-row", actions) : null);
}

function sourceFile(file) {
  return node("div", "file-line",
    node("span", "file-source", file.source_name || file.label || file.name),
    field("导入名称", file.name, name => request("disk.set_name", {id: file.id, name}), {key: "file-" + file.id}),
    diskButton("移除", "remove_file", {id: file.id}, "btn-ghost"));
}

function showMapping(disk) {
  const slots = disk.material_slots || [];
  const issueList = disk.issues || [];
  const ownedIssues = new Set();
  const unresolvedSlots = slots.filter(slot => !["matched", "manual"].includes(slot.status));
  const elements = slots.map(slot => {
    const textures = slot.textures || [];
    const ids = new Set(textures.map(tex => tex.id));
    const problems = issueList.filter(issue => issue.slot === slot.slot || ids.has(issue.file_id));
    problems.forEach(issue => ownedIssues.add(issue.id));
    const choices = slot.options || [];
    const resolved = ["matched", "manual"].includes(slot.status);
    const hasBlocking = problems.some(p => p.blocking);
    const dotTone = hasBlocking ? "danger" : (!resolved || problems.length ? "warn" : "online");
    const chips = textures.map(tex => {
      const labels = {base_color: "BC", normal: "NRM", packed_arm: "ORM"};
      const role = tex.role || (disk.files || []).find(f => f.id === tex.id)?.role;
      return pill([labels[role], tex.summary].filter(Boolean).join(" · ") || tex.label);
    });
    const missingHint = !resolved && slot.missing_roles?.length
      ? `缺：${slot.missing_roles.join(" / ")}`
      : (resolved ? "已匹配" : "待指认贴图组");
    const summary = node("summary", "",
      node("span", "slot-left", dot(dotTone), node("span", "slot-title", slot.slot),
        node("span", "instance-name", slot.name || missingHint)),
      node("span", "flow",
        chips.length ? chips : (!resolved ? pill(missingHint, hasBlocking ? "danger" : "warn") : null),
        icon("chev", "fold-chev")));
    const edit = resolved ? field("材质实例名", slot.name, name =>
      request("disk.set_material_name", {slot: slot.slot, name}), {key: "slot-" + slot.slot}) : null;
    const select = !resolved && choices.length ? segmentedChoice("从已载入贴图组中选择", choices, slot.group, value =>
      request("disk.set_slot_texture_set", {slot: slot.slot, group: value})) : null;
    const replaceBar = resolved ? node("div", "btn-row",
      diskButton(
        node("span", "flow", icon("file"), `更换 / 补选「${slot.slot}」贴图`),
        "select_slot_files", {slot: slot.slot}, "btn-subtle compact",
        `重新选择贴图文件并绑定到「${slot.slot}」槽`
      )) : null;
    const body = node("div", "slot-body", select, problems.map(issueRow), edit, textures.map(sourceFile), replaceBar);
    const details = node("details", "slot-row", summary, body);
    details.open = problems.length > 0 || !resolved;
    return details;
  });
  const remaining = issueList.filter(issue => !ownedIssues.has(issue.id));
  const blocked = issueList.filter(issue => issue.blocking).length;
  const statusPill = blocked
    ? pill(`${blocked} 项待处理`, "danger", true)
    : slots.length
      ? pill(`${slots.length} 个材质槽已匹配`, "ok", true)
      : pill(disk.slot_status === "pending" ? "槽位待 UE 确认" : "预检通过", "cyan");
  const packed = typeof disk.packed_summary === "string"
    ? disk.packed_summary
    : (disk.packed_summary?.label || disk.packed_summary?.summary || "");

  const quickAssignBar = unresolvedSlots.length ? node("div", "disk-callout",
    node("div", "disk-callout-copy",
      node("span", "sub-title", disk.texture_count ? `尚有 ${unresolvedSlots.length} 个材质槽待补齐贴图` : `已识别 ${slots.length} 个材质槽，尚未载入贴图`),
      node("p", "quiet", disk.texture_count
        ? "可批量多选缺失贴图自动匹配，或直接点击下方对应槽位逐槽指认。"
        : "点击「选择贴图文件」可直接看到并多选 PNG / TGA 贴图自动按槽匹配，也可以在下方逐槽指认。")),
    node("div", "btn-row",
      diskButton(
        node("span", "flow", icon("file"), "选择贴图文件（可多选，自动匹配）"),
        "select_textures", {}, "btn-hero compact",
        "直接显示并多选 PNG / TGA 贴图，系统自动按命名匹配到各个材质槽"
      ),
      diskButton(
        node("span", "flow", icon("folder"), "从贴图目录匹配"),
        "select_folder", {}, "btn-subtle compact",
        "选定贴图所在文件夹自动扫描（系统目录窗口不显示内部文件）"
      ),
      diskButton(
        "仅导入网格", "set_import_mode", {mode: "without_materials"}, "btn-ghost",
        "跳过自动材质，仅导入静态网格"
      ))) : null;

  return node("section", "af-card",
    node("div", "bar-between",
      node("span", "fold-head-left", icon("layers"), slots.length ? "材质映射" : "文件预检"),
      statusPill),
    quickAssignBar,
    packed ? node("p", "quiet", packed) : null,
    node("div", "slot-table", elements, remaining.map(issueRow)),
    !slots.length && !remaining.length ? node("p", "quiet", "检查完成，可以继续导入。") : null);
}

function showDraft(disk) {
  const naming = disk.naming || {};
  const fields = [
    ["main_name", "资产主名", naming.main_name || ""],
    ["mesh_prefix", "模型前缀", naming.mesh_prefix || "SM_"],
    ["material_prefix", "材质前缀", naming.material_prefix || "MI_"],
    ["texture_prefix", "贴图前缀", naming.texture_prefix || "T_"],
  ].map(([key, lbl, val]) => field(lbl, val, next => request("disk.set_naming", {[key]: next}), {key, live: true}));

  const hasMesh = (disk.files || []).some(file => file.mesh);
  const modeChoice = hasMesh ? segmentedChoice("导入内容", [
    {value: "with_materials", label: "创建并绑定材质"},
    {value: "without_materials", label: "跳过自动材质"},
    {value: "textures_only", label: "仅贴图"},
  ], disk.import_mode || "with_materials", value => request("disk.set_import_mode", {mode: value})) : null;

  const ueDirs = disk.ue_dirs?.length ? disk.ue_dirs : [disk.target_parent || "/Game"];
  const dirOptions = ueDirs.map(dir => ({
    value: dir,
    label: dir,
    badge: dir === disk.content_browser_dir ? "内容浏览器" : "",
  }));
  const newSubdirBtn = button(node("span", "flow", icon("plus"), "新建子目录"), null, "btn-subtle compact", "在当前 UE 目录下创建子目录路径");
  newSubdirBtn.addEventListener("click", () => openNewUeSubdirPopover(newSubdirBtn, disk.target_parent || "/Game"));

  const dirDropdown = dropdown(dirOptions, disk.target_parent || "/Game",
    path => request("disk.set_target", {path}), {
      compact: true,
      icon: "folder",
      searchable: true,
      searchPlaceholder: "搜索 UE 内容目录，如 /Game/Props…",
      title: "从 UE 工程现有 /Game 目录中点选目标位置",
      footerAction: {label: "新建子目录…", onClick: () => openNewUeSubdirPopover(newSubdirBtn, disk.target_parent || "/Game")},
    });
  dirDropdown.classList.add("disk-dir-select");

  const syncCbBtn = diskButton(
    node("span", "flow", icon("folderOpen"), "同步内容浏览器"),
    "sync_content_browser_dir", {}, "btn-subtle compact",
    disk.content_browser_dir
      ? `一键切换为内容浏览器当前目录：${disk.content_browser_dir}`
      : "读取 UE 内容浏览器当前选中的 /Game 文件夹"
  );

  const manualPathFold = fold("手动输入路径", field("UE 项目内容路径", disk.target_parent || "/Game",
    path => request("disk.set_target", {path}), {maxLength: 180, key: "target"}), {sub: true});

  const targetConflict = (disk.issues || []).find(i => i.action === "set_naming");
  const targetBadge = targetConflict
    ? pill(targetConflict.empty_target_dir ? "空目录占用" : "目标已有资产", "danger", true)
    : (disk.target ? pill("目标路径可用", "ok") : null);

  const importButton = diskButton(
    disk.slot_status === "pending" ? "读取材质槽" : "确认导入",
    "import", {token: disk.token}, "btn-hero"
  );
  importButton.disabled = !disk.can_import;

  const mapped = new Set((disk.material_slots || []).flatMap(slot => (slot.textures || []).map(f => f.id)));
  const otherFiles = (disk.files || []).filter(file => !mapped.has(file.id));

  return [
    node("section", "af-card",
      node("div", "fields", fields),
      modeChoice ? node("div", "af-separated", modeChoice) : null,
      presetsCard(disk, true),
      hasMesh && disk.import_mode !== "textures_only" ? diskMeshOptionsCard(disk, true) : null),
    showMapping(disk),
    otherFiles.length ? fold("查看与编辑其他文件",
      node("div", "col-stack", otherFiles.map(sourceFile)),
      {icon: "file", badge: `${otherFiles.length} 个文件`}) : null,
    node("section", "af-card commit-bar",
      node("div", "bar-between",
        node("div", "field",
          node("div", "flow", node("span", "label", "UE 导入目标目录"), targetBadge),
          node("span", "path-text", disk.target || disk.target_parent || "/Game")),
        node("div", "btn-row", importButton)),
      node("div", "disk-dir-bar", dirDropdown, syncCbBtn, newSubdirBtn),
      manualPathFold),
  ];
}

function displayPath(path) {
  return typeof path === "string" ? path.split("/").pop().split(".").pop() : "";
}

function lookdevAction(disk, receipt, meshMissing = false) {
  if (!receipt.lookdev_asset_path && !(receipt.meshes || []).length) return null;
  const ready = disk.lookdev || {};
  const title = meshMissing
    ? "静态网格已从 UE 工程中移除，无法送棚；请重新导入。"
    : "送入 LookDevSuite 18% 标准棚进行色彩、材质与光照检查";
  const needsPanel = !meshMissing && ["panel_failed", "panel_timeout", "framing_failed"].includes(ready.status);
  const label = meshMissing
    ? "LookDevSuite · 模型已移除"
    : (ready.status === "opening"
        ? "正在打开标准棚并居中取景…"
        : (needsPanel ? "重试打开 LookDevSuite 面板" : "LookDevSuite · 色彩与棚检"));
  const ctl = node("button", "btn-lookdev", lookdevIcon(), label);
  ctl.type = "button";
  ctl.dataset.tooltip = meshMissing ? title : (ready.message || title);
  ctl.disabled = meshMissing || !receipt.lookdev_asset_path || !(receipt.material_instances || []).length
    || ["missing", "unavailable", "disabled", "incompatible", "opening", "busy"].includes(ready.status);
  ctl.addEventListener("click", () => request(needsPanel ? "disk.lookdev_retry" : "disk.lookdev"));
  return ctl;
}

function showReceipt(disk) {
  const receipt = disk.receipt;
  const live = disk.receipt_live || null;
  const isStale = Boolean(live?.stale);
  const meshMissing = live ? !live.mesh_exists : false;
  const missingSet = new Set(live?.missing_paths || []);
  const paths = [receipt.meshes || [], receipt.material_instances || [], receipt.textures || []];
  const totalCount = paths.flat().length;
  const metrics = ["静态网格", "材质实例", "贴图"].map((lbl, idx) =>
    node("div", "metric", node("strong", "", String(paths[idx].length)), node("span", "", lbl)));
  const slots = (receipt.slots || []).map(slot =>
    pill(typeof slot === "string" ? slot : slot.slot || slot.name || "", "cyan"));
  const time = typeof receipt.elapsed_seconds === "number" ? ` · 耗时 ${receipt.elapsed_seconds.toFixed(1)} 秒` : "";
  const generated = fold("查看生成的资产",
    node("ul", "receipt-list", paths.flat().map(p => {
      const gone = missingSet.has(p);
      return node("li", gone ? "receipt-missing-row" : "",
        node("span", "", displayPath(p)),
        gone ? pill("已从 UE 移除", "danger") : null);
    })),
    {icon: "file", badge: isStale ? `剩余 ${live.existing} / ${totalCount} 个` : `${totalCount} 个 UE 资产`, sub: true});
  const lookdevBtn = lookdevAction(disk, receipt, meshMissing);
  const meshName = displayPath(receipt.lookdev_asset_path || receipt.meshes?.[0] || "");
  const banner = !isStale ? lookdevBanner(disk.lookdev, meshName, () => request("disk.lookdev_retry")) : null;
  const staleNotice = isStale ? node("div", "lookdev-banner warn",
    node("div", "lookdev-banner-body",
      node("div", "lookdev-banner-title", dot("warn"), `检测到 ${live.missing} / ${live.total} 个资产已从 UE 工程中移除`),
      node("p", "quiet", meshMissing
        ? "静态网格已不在工程内。点击下方「重新开始本地导入」即可载入新文件。"
        : "部分贴图或材质已移除，可重新导入，或点击「核对剩余资产」检查现存文件。"))) : null;

  const newImportTopBtn = diskButton(
    node("span", "flow", icon("plus"), "导入新资产"),
    "clear", {}, "btn-subtle compact",
    "清空当前导入回执，返回选择新的 FBX 与贴图"
  );
  const actions = isStale
    ? node("div", "receipt-cta-grid af-separated",
        diskButton(node("span", "flow", icon("file"), "重新开始本地导入"), "clear", {}, "btn-hero",
          "清除此旧回执，重新选择本地 FBX 与贴图"),
        diskButton(node("span", "flow", icon("shield"), "核对剩余资产"), "review", {}, "btn-subtle"))
    : node("div", lookdevBtn ? "receipt-cta-grid af-separated" : "btn-row af-separated",
        diskButton(node("span", "flow", icon("shield"), "开始资产质检"), "review", {}, "btn-hero",
          "对刚导入的资产跑 UE 实测质检（面数、碰撞、光照 UV、材质参数）"),
        lookdevBtn);
  const footerRow = !isStale ? node("div", "receipt-footer-row",
    node("span", "quiet", banner ? "如需导入下一件道具，点右侧按钮即可开始。" : "可先跑「资产质检」核验引擎指标，或直接进入 LookDevSuite 做色彩与光照检查。"),
    diskButton(node("span", "flow", icon("plus"), "开始下一批本地导入"), "clear", {}, "btn-subtle compact",
      "返回本地导入选文件界面，开始导入新资产")) : null;
  const headerBadge = isStale
    ? pill(`部分已移除 · 缺 ${live.missing} 项`, "warn", true)
    : pill(paths[1].length ? "材质绑定就绪" : "网格已导入", "ok");
  return node("section", "af-card",
    node("div", "bar-between",
      node("div", "flow", dot(isStale ? "warn" : "online"),
        node("div", "", node("div", "section-title", isStale ? "历史导入回执（资产已变动）" : "导入完成"),
          node("div", "quiet", (receipt.target || disk.target || "") + time))),
      node("div", "btn-row", headerBadge, newImportTopBtn)),
    node("div", "totals", metrics),
    slots.length ? node("div", "flow", slots) : null,
    receipt.meshes?.length && !slots.length ? node("p", "quiet", "网格材质待绑定。") : null,
    staleNotice,
    generated,
    actions,
    banner,
    footerRow);
}

function showDisk() {
  const disk = state.disk || {};
  if (disk.receipt?.receipt) {
    return node("div", "disk-panel", showReceipt(disk));
  }
  if (disk.mesh_count || disk.texture_count) {
    const header = node("div", "bar-between",
      node("div", "flow",
        node("span", "section-title", "本地素材预检"),
        pill(`零写入预检 · ${disk.mesh_count || 0} 模型 / ${disk.texture_count || 0} 贴图`, "cyan")),
      node("div", "btn-row",
        diskButton("添加贴图", "select_textures", {}, "btn-subtle compact", "直接显示并多选 PNG / TGA 贴图文件"),
        diskButton("添加文件", "select_files", {}, "btn-subtle compact", "多选 FBX 模型或贴图文件"),
        diskButton("扫描文件夹", "select_folder", {}, "btn-ghost", "选定文件夹自动扫描（系统目录框不显示内部文件）"),
        diskButton("清空", "clear", {}, "btn-ghost")));
    const draft = node("div", "disk-panel", header, ...showDraft(disk));
    acceptDrop(draft);
    return draft;
  }
  const intake = node("section", "af-card intake",
    node("div", "intake-icon", icon("file")),
    node("div", "section-title", "选择模型和贴图"),
    node("p", "quiet", "支持 1 个静态 FBX 与多张 PNG / TGA 贴图一起预检；零写入核对位深、通道与材质槽后再导入 UE。"),
    node("div", "btn-row",
      diskButton(
        node("span", "flow", icon("file"), "选择模型 / 贴图文件（可多选）"),
        "select_files", {}, "btn-hero",
        "直接显示 FBX 与 PNG / TGA 文件，支持按住 Ctrl 或 Shift 多选"
      ),
      diskButton(
        node("span", "flow", icon("folder"), "扫描文件夹"),
        "select_folder", {}, "btn-subtle",
        "选定目录并扫描其中文件（Windows 文件夹窗口默认不显示内部文件）"
      )),
    node("p", "micro-note", "推荐优先点「选择模型 / 贴图文件」，可直接看到 FBX 与贴图；或点「扫描文件夹」整目录载入。"));
  acceptDrop(intake);
  return node("div", "disk-panel", presetsCard(disk, false), diskMeshOptionsCard(disk, false), intake);
}

function focusInfo() {
  const item = document.activeElement;
  return item?.dataset?.focusKey ? {key: item.dataset.focusKey, start: item.selectionStart, end: item.selectionEnd} : null;
}

function render() {
  closeOverlays();
  tabs.forEach(item => item.setAttribute("aria-current", item.dataset.mode === mode ? "page" : "false"));
  const focused = focusInfo();
  content.dataset.currentMode = mode;
  if (mode === "disk") content.replaceChildren(showDisk());
  else if (window.assetForgeLibrary) window.assetForgeLibrary.render(content, mode, state, request);
  else content.replaceChildren(node("div", "af-card", "当前预览缺少工作台资源。"));
  const replacement = focused && [...content.querySelectorAll("[data-focus-key]")]
    .find(item => item.dataset.focusKey === focused.key);
  if (replacement) {
    replacement.focus({preventScroll: true});
    if (focused.start !== null) replacement.setSelectionRange(focused.start, focused.end);
  }
}

async function request(action, params = {}) {
  if (pending) return null;
  const originMode = mode;
  pending = true;
  content.setAttribute("aria-busy", "true");
  updateConnection(connected || true, true);
  const actionMessages = {
    "disk.select_files": "等待系统文件窗口…",
    "disk.select_folder": "等待系统文件窗口…",
    "disk.import": "正在导入并核验本批资产…",
    "disk.lookdev": "正在唤起 LookDevSuite…",
  };
  if (action in actionMessages) setStatus(actionMessages[action], "cyan");
  let data = null;
  try {
    const headers = {"X-AssetForge-Token": token || ""};
    const options = {headers, cache: "no-store"};
    if (action !== "state") {
      headers["Content-Type"] = "application/json";
      Object.assign(options, {method: "POST", body: JSON.stringify({action, params: {...params, workbench_mode: mode}})});
    }
    const response = await fetch(action === "state" ? "/api/state" : "/api/action", options);
    data = await response.json();
    if (!response.ok || data.ok === false) throw new Error(data.message || "操作暂时无法完成。");
    if (data.meta) updateMetaUI(data.meta);
    for (const key of ["gate", "review", "disk"]) if (data[key]) state[key] = data[key];
    if (mode === originMode && modes.includes(data.mode)) {
      mode = data.mode;
      sessionStorage.setItem("assetForgeMode", mode);
    }
    updateConnection(true, false);
    const msg = data.message || data.disk?.message || "就绪";
    setStatus(msg, "online");
  } catch (error) {
    data = null;
    updateConnection(false, false);
    setStatus(error.message || "无法连接 Unreal Editor，请从 UE 工具栏重开工作台。", "error");
  } finally {
    pending = false;
    content.setAttribute("aria-busy", "false");
  }
  if (data && (mode === "disk" || data.mode === "review" || data.gate || data.review)) render();
  if (action !== "ui.mode" && mode !== originMode && data?.mode !== mode) {
    queueMicrotask(() => request("ui.mode"));
  }
  if (data?.disk?.lookdev?.status === "opening") {
    clearTimeout(lookdevTimer);
    lookdevTimer = setTimeout(() => request("disk.lookdev_status"), 500);
  }
  return data;
}

tabs.forEach(item => item.addEventListener("click", () => {
  mode = item.dataset.mode;
  sessionStorage.setItem("assetForgeMode", mode);
  request("ui.mode").then(render);
}));

window.addEventListener("dragover", event => {
  if (event.dataTransfer.types.includes("Files")) event.preventDefault();
});
window.addEventListener("drop", event => event.preventDefault());
request("state").then(render);
