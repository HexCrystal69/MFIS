/**
 * Custom interactive HTML5 Canvas Force-Directed Knowledge Graph.
 * No external layout libraries needed. Supports zooming, node dragging, and selection details.
 */

class KnowledgeGraph {
  constructor(canvasId, detailCardId) {
    this.canvas = document.getElementById(canvasId);
    this.detailCard = document.getElementById(detailCardId);
    if (!this.canvas) return;
    
    this.ctx = this.canvas.getContext('2d');
    this.nodes = [];
    this.edges = [];
    
    // Physics constants
    this.kRepulsion = 800; // Force pushing nodes apart
    this.kAttraction = 0.06; // Force pulling connected nodes
    this.gravity = 0.02;     // Pull towards center
    this.damping = 0.85;     // Velocity damping
    
    this.selectedNode = null;
    this.draggedNode = null;
    
    this.width = this.canvas.clientWidth;
    this.height = this.canvas.clientHeight;
    
    // Set internal dimensions
    this.canvas.width = this.width;
    this.canvas.height = this.height;
    
    // Mouse listeners
    this.canvas.addEventListener('mousedown', (e) => this.handleMouseDown(e));
    this.canvas.addEventListener('mousemove', (e) => this.handleMouseMove(e));
    this.canvas.addEventListener('mouseup', () => this.handleMouseUp());
    this.canvas.addEventListener('click', (e) => this.handleClick(e));
    
    // Start simulation loop
    this.active = true;
    this.tick();
  }

  setGraphData(nodesData, edgesData) {
    // Keep old positions if nodes exist to avoid resetting layout on updates
    const positionMap = {};
    this.nodes.forEach(n => {
      positionMap[n.id] = { x: n.x, y: n.y };
    });

    const typeColors = {
      "Company": "#00e5ff",      // Cyan
      "Executive": "#a200ff",    // Purple
      "Competitor": "#ff3b30",   // Red
      "Product": "#00ff66",      // Green
      "Event": "#ffaa00"         // Amber
    };

    this.nodes = nodesData.map(node => {
      const oldPos = positionMap[node.id];
      return {
        ...node,
        x: oldPos ? oldPos.x : this.width / 2 + (Math.random() - 0.5) * 100,
        y: oldPos ? oldPos.y : this.height / 2 + (Math.random() - 0.5) * 100,
        vx: 0,
        vy: 0,
        radius: node.val ? Math.max(12, node.val / 1.5) : 12,
        color: typeColors[node.type] || "#ffffff"
      };
    });

    this.edges = edgesData.map(edge => {
      return {
        source: this.nodes.find(n => n.id === edge.source),
        target: this.nodes.find(n => n.id === edge.target),
        relation: edge.relation
      };
    }).filter(e => e.source && e.target); // Exclude dangling edges
    
    this.selectedNode = null;
    this.updateDetailCard();
  }

  tick() {
    if (!this.active) return;
    
    this.updatePhysics();
    this.draw();
    
    requestAnimationFrame(() => this.tick());
  }

  updatePhysics() {
    // 1. Repulsion (between all nodes)
    for (let i = 0; i < this.nodes.length; i++) {
      const nodeA = this.nodes[i];
      for (let j = i + 1; j < this.nodes.length; j++) {
        const nodeB = this.nodes[j];
        
        const dx = nodeA.x - nodeB.x;
        const dy = nodeA.y - nodeB.y;
        const dist = Math.sqrt(dx * dx + dy * dy) || 1.0;
        
        if (dist < 300) {
          const force = this.kRepulsion / (dist * dist);
          const fx = (dx / dist) * force;
          const fy = (dy / dist) * force;
          
          nodeA.vx += fx;
          nodeA.vy += fy;
          nodeB.vx -= fx;
          nodeB.vy -= fy;
        }
      }
    }

    // 2. Attraction (along edges)
    this.edges.forEach(edge => {
      const nodeA = edge.source;
      const nodeB = edge.target;
      
      const dx = nodeA.x - nodeB.x;
      const dy = nodeA.y - nodeB.y;
      const dist = Math.sqrt(dx * dx + dy * dy) || 1.0;
      
      const force = dist * this.kAttraction;
      const fx = (dx / dist) * force;
      const fy = (dy / dist) * force;
      
      nodeA.vx -= fx;
      nodeA.vy -= fy;
      nodeB.vx += fx;
      nodeB.vy += fy;
    });

    // 3. Gravity (towards center)
    const centerX = this.width / 2;
    const centerY = this.height / 2;
    this.nodes.forEach(node => {
      if (node === this.draggedNode) return;
      
      node.vx += (centerX - node.x) * this.gravity;
      node.vy += (centerY - node.y) * this.gravity;
      
      // Update velocities and positions
      node.x += node.vx;
      node.y += node.vy;
      node.vx *= this.damping;
      node.vy *= this.damping;
    });
  }

  draw() {
    // Clear canvas
    this.ctx.clearRect(0, 0, this.width, this.height);
    
    // Draw links
    this.ctx.lineWidth = 1;
    this.edges.forEach(edge => {
      this.ctx.strokeStyle = "rgba(255, 255, 255, 0.12)";
      this.ctx.beginPath();
      this.ctx.moveTo(edge.source.x, edge.source.y);
      this.ctx.lineTo(edge.target.x, edge.target.y);
      this.ctx.stroke();
      
      // Draw relation label mid-way
      const midX = (edge.source.x + edge.target.x) / 2;
      const midY = (edge.source.y + edge.target.y) / 2;
      this.ctx.font = "8px JetBrains Mono";
      this.ctx.fillStyle = "rgba(255, 255, 255, 0.4)";
      this.ctx.textAlign = "center";
      this.ctx.fillText(edge.relation, midX, midY - 4);
    });

    // Draw nodes
    this.nodes.forEach(node => {
      this.ctx.beginPath();
      this.ctx.arc(node.x, node.y, node.radius, 0, 2 * Math.PI);
      
      // Highlight selected
      if (node === this.selectedNode) {
        this.ctx.fillStyle = node.color;
        this.ctx.shadowBlur = 15;
        this.ctx.shadowColor = node.color;
      } else {
        this.ctx.fillStyle = "rgba(10, 15, 24, 0.9)";
        this.ctx.strokeStyle = node.color;
        this.ctx.lineWidth = 2;
        this.ctx.shadowBlur = 0;
      }
      
      this.ctx.fill();
      if (node !== this.selectedNode) {
        this.ctx.stroke();
      }
      this.ctx.shadowBlur = 0; // Reset

      // Draw Labels
      this.ctx.font = "11px Outfit";
      this.ctx.fillStyle = "#ffffff";
      this.ctx.textAlign = "center";
      this.ctx.fillText(node.label, node.x, node.y + node.radius + 14);
    });
  }

  // Event handlers
  getMousePos(e) {
    const rect = this.canvas.getBoundingClientRect();
    return {
      x: e.clientX - rect.left,
      y: e.clientY - rect.top
    };
  }

  handleMouseDown(e) {
    const pos = this.getMousePos(e);
    const clicked = this.nodes.find(n => {
      const dx = n.x - pos.x;
      const dy = n.y - pos.y;
      return (dx * dx + dy * dy) < (n.radius * n.radius + 100);
    });

    if (clicked) {
      this.draggedNode = clicked;
      this.selectedNode = clicked;
      this.updateDetailCard();
    }
  }

  handleMouseMove(e) {
    if (this.draggedNode) {
      const pos = this.getMousePos(e);
      this.draggedNode.x = pos.x;
      this.draggedNode.y = pos.y;
      this.draggedNode.vx = 0;
      this.draggedNode.vy = 0;
    }
  }

  handleMouseUp() {
    this.draggedNode = null;
  }

  handleClick(e) {
    const pos = this.getMousePos(e);
    const clicked = this.nodes.find(n => {
      const dx = n.x - pos.x;
      const dy = n.y - pos.y;
      return (dx * dx + dy * dy) < (n.radius * n.radius + 100);
    });

    if (!clicked) {
      this.selectedNode = null;
      this.updateDetailCard();
    }
  }

  updateDetailCard() {
    if (!this.detailCard) return;
    
    if (!this.selectedNode) {
      this.detailCard.innerHTML = `
        <div style="color: var(--text-muted); text-align: center; margin-top: 40px;">
          Click any node in the map to display corporate properties, competitor summaries, or event descriptions.
        </div>
      `;
      return;
    }
    
    // Construct descriptions based on node types
    const infoMap = {
      "AAPL": "Anchor device technology manufacturer. Main revenue driver is iPhone ecosystem sales alongside services segment.",
      "TSLA": "Global electric vehicle and solar utility designer. High volatility risk profile with core focus on Full Self-Driving AI.",
      "MSFT": "Infrastructure software and cloud infrastructure provider (Azure). Heavy stakeholder investment in OpenAI models.",
      "NVDA": "Leading designer of graphics cards and AI accelerators. Dominates enterprise computing centers globally.",
      "exec_cook": "Chief Executive Officer of Apple Inc., driving product pipelines and services diversification since 2011.",
      "exec_musk": "Chief Executive Officer of Tesla Inc., leading EV production, product strategy, and robotics research programs.",
      "exec_nadella": "Chief Executive Officer of Microsoft Corporation, spearheading cloud migration and AI portfolio expansion.",
      "exec_huang": "Co-founder and CEO of Nvidia Corporation, creator of GPUs and CUDA computing architecture.",
      "COMP_GOOG": "Key competitor in cloud platforms, artificial intelligence, and operating systems (Android).",
      "COMP_AMZN": "Leading operator of Amazon Web Services (AWS), the primary cloud competitor to Microsoft Azure.",
      "COMP_AMD": "Core hardware competitor to Nvidia in graphic accelerators and advanced AI server packages.",
      "prod_blackwell": "Nvidia's newest high-density Blackwell graphics hardware architecture, scaling core AI learning parameters.",
      "evt_robotaxi": "Tesla's highly-anticipated autonomous vehicle reveal event, debuting steering-less Cybercabs."
    };

    const node_desc = infoMap[this.selectedNode.id] || "Relational element linked within the active corporate data network.";

    this.detailCard.innerHTML = `
      <div style="display:flex; flex-direction:column; gap:12px;">
        <span class="badge ${this.selectedNode.type === 'Company' ? 'cyan' : (this.selectedNode.type === 'Executive' ? 'purple' : (this.selectedNode.type === 'Competitor' ? 'red' : (this.selectedNode.type === 'Product' ? 'green' : 'amber')))}">${this.selectedNode.type}</span>
        <h3 style="color:#fff; margin-top:4px;">${this.selectedNode.label}</h3>
        <p style="font-size:0.88rem; color:var(--text-main); margin-top:8px; line-height:1.5;">${node_desc}</p>
        <div style="margin-top:12px; border-top:1px solid var(--border-color); padding-top:12px;">
          <small style="color:var(--text-muted); display:block; font-family:var(--font-mono)">ID Reference: ${this.selectedNode.id}</small>
        </div>
      </div>
    `;
  }
}
