// Shapes of the board the Prudex API returns (backend core/schemas.py WarRoomPayload).

export interface GraphData {
  domain_physics: {
    domain: 'QUICK_COMMERCE' | 'B2B_SAAS' | 'MARKETPLACE' | 'HARDWARE_CAPEX' | 'DEEPTECH' | 'CONSUMER_SOCIAL' | 'HYPERLOCAL_LOGISTICS' | 'D2C_BRAND' | 'FINTECH' | 'HEALTHTECH' | 'EDTECH' | 'GENERAL_BUSINESS';
    customer_mode: 'B2B' | 'B2C' | 'MULTI_SIDED';
    business_model: string;
    unit_economic_law: string;
    primary_constraint: string;
    friction_lenses: string[];
    metric_lenses: string[];
    competitor_lenses: string[];
    forbidden_mechanics: string[];
    classification_rationale: string;
    sector?: string;
    sector_label?: string;
  };
  nodes: Array<{
    id: string;
    node_title: string;
    label: string;
    node_verdict: string;
    type: string;
    node_type: 'core' | 'icp' | 'trade_off' | 'drop_off' | 'solution';
    sentiment_type: 'red' | 'green';
    node_status: 'GREEN' | 'RED' | 'GREY';
    problem_statement: string;
    summary: string;
    metric?: string;
    detailed_analysis: string;
    persona_name?: string;
    persona_type?: string;
    persona_profiles: string[];
    persona_context?: Record<string, string>;
    persona_icon?: string;
    first_person_sentiment?: string;
    suggested_solution: string;
    source_tag?: string;
    level?: number;
    // How many simulated panel voices raised this friction, e.g. "Flagged by 7/50 voices".
    consensus_weight?: number;
    consensus_label?: string;
    evidence?: string[];
  }>;
  edges: Array<{
    source: string;
    target: string;
    relationship: string;
    injected?: boolean;
    color?: string;
  }>;
  board_summary: {
    investment_thesis: string;
    zero_to_one_moves: Array<{
      sequence: number;
      methodology: 'ZERO_TO_ONE' | 'SHOE_DOG';
      action: string;
      operating_detail: string;
      success_signal: string;
      failure_trigger: string;
    }>;
    shoe_dog_execution: Array<{
      sequence: number;
      methodology: 'ZERO_TO_ONE' | 'SHOE_DOG';
      action: string;
      operating_detail: string;
      success_signal: string;
      failure_trigger: string;
    }>;
    metrics: Array<{
      metric: string;
      test_boundary: string;
      cadence: string;
      owner: string;
      why_it_matters: string;
    }>;
    first_30_days: string[];
    failure_conditions: string[];
    capital_discipline: string;
    core_kpis: string[];
    hard_data_metrics: string[];
    tactical_execution: string[];
    mvp_definition?: string;
    north_star_metric?: string;
    cheat_sheet_notes?: string[];
    // One step per top friction on the board; target_node_id is that node's id.
    steps?: Array<{ target_node_id: string; concrete_action: string; validation_metric: string; timeframe: string }>;
  };
  market_sentiment: {
    personas: Array<{
      id: string;
      name: string;
      designation: string;
      market_importance: string;
      verdict: string;
      sentiment: 'POSITIVE' | 'CYNICAL' | 'SKEPTICAL' | 'NEGATIVE' | 'NEUTRAL';
      purchasing_power_tier: 'VALUE_CONSTRAINED' | 'MASS_MARKET' | 'ASPIRATIONAL' | 'AFFLUENT' | 'ENTERPRISE_BUDGET';
      segment_type: 'CONSUMER' | 'B2B';
      city: string;
      state_or_region: string;
      verdict_structure_id: string;
      source: string;
      segment?: string;
      situation?: string;
      current_workaround?: string;
      current_spend?: string;
      switching_trigger?: string;
      deal_breaker?: string;
      evidence_basis?: string;
      personality_type?: string;
      personality_trait?: string;
      top_issue?: string;
      would_win_me?: string;
    }>;
    consumer_responses: Array<{ persona: string; response: string; source: string }>;
    market_precedents: MarketPrecedent[];
  };
  competitor_foresight: {
    named_competitors: Array<{
      name: string;
      category: 'DIRECT' | 'INDIRECT' | 'LOCAL_ALTERNATIVE';
      market: 'INDIA';
      alternative_type: 'INDIAN_STARTUP' | 'LOCAL_WORKFLOW' | 'UNORGANISED_ALTERNATIVE' | 'GLOBAL_INCUMBENT';
      competitive_pressure: string;
      /** The three answers for this buyer; missing on boards saved before they existed. */
      why_buyers_pick_it?: string;
      where_it_falls_short?: string;
      founder_move?: string;
      current_signal?: string;
      recent_product_or_market_move: string;
      india_relevance: string;
      evidence_status: 'SOURCE_LINKED' | 'HYPOTHESIS';
      evidence_source: string;
      evidence_url: string;
      tier?: CompetitorTier | '';
      strength?: number | null;
      what_it_does?: string;
      matched_to_brief?: boolean;
      /** Online check, set by code. Missing on boards saved before it existed. */
      web_status?: 'found' | 'not_found' | 'not_checked';
      web_url?: string;
      web_checked_on?: string;
      web_note?: string;
      /** Copied exactly from the company's own page at web_url. */
      web_price?: string;
    }>;
    web_check?: { enabled?: boolean; note?: string; searches?: number; checked_on?: string };
    /** How much of the list is checked, and whether it is short. */
    competitor_note?: string;
    market_grounding: Array<{
      id: string;
      source_family: 'YC' | 'INC42' | 'LOCAL_WORKFLOW' | 'FOUNDER_RESEARCH' | 'WEB_PAGE';
      source_reference: string;
      source_url: string;
      claim_or_research_angle: string;
      evidence_status: 'SOURCE_LINKED' | 'HYPOTHESIS';
    }>;
    incumbent_strength: number;
    category_density: number;
    saturation_index: number;
    saturation_formula: string;
    confidence?: number;
    evidence_level?: 'low' | 'medium' | 'high';
    evidence_note?: string;
    /** The parts that add up to confidence, and the facts they come from (backend engines/confidence.py). */
    confidence_parts?: Array<{ key: string; label: string; points: number; out_of: number; detail: string }>;
    confidence_inputs?: Record<string, number | string | number[] | null> | null;
    /** Closest real companies (YC startups and Wikidata businesses), closest first. */
    real_cases?: RealCase[];
    sector?: string;
    sector_label?: string;
    durability?: { score: number; note: string };
    timeline_plain?: { year_1: string; year_5: string; year_10_plus: string };
    standout_wedge: string;
    foresight_timeline: {
      months_down_the_line: string;
      years_down_the_line: string;
      decades_down_the_line: string;
    };
  };
  warnings?: string[];
  /** Notes from talks with real buyers, added by the founder. */
  interviews?: InterviewNote[];
  prompt?: string;
  /** Set by the client when the board is first generated; the key it is saved under. */
  board_id?: string;
}

/** One real company from the corpus that resembles the idea (backend RealCase). */
export type RealCase = {
  id: string;
  name: string;
  one_liner: string;
  description: string;
  status: 'Active' | 'Acquired' | 'Inactive' | 'Public';
  outcome: string;
  batch: string;
  launched_year: number | null;
  industry: string;
  regions: string[];
  website: string;
  source_url: string;
  similarity: number;
  source: string;
  source_kind: 'startup' | 'established';
  source_type: 'YC' | 'Wikidata';
};

/** A market note copied from one real company in the YC or Wikidata corpus. */
export type MarketPrecedent = {
  case_id: string;
  title: string;
  insight: string;
  source: string;
  source_type: 'YC' | 'Wikidata';
  source_url: string;
};

export type CompetitorTier = 'MNC_INCUMBENT' | 'TRADITIONAL_BUSINESS' | 'LOCAL_HABIT' | 'STARTUP' | 'WEB_FOUND';

export type InterviewAnswer = 'would_buy' | 'would_not' | 'unsure';

export type InterviewNote = {
  id: string;
  /** The buyer's role only; never a name. */
  role: string;
  said: string;
  answer: InterviewAnswer;
  added_on: string;
  /** The closest risk card, or null when none is close. */
  node_id: string | null;
};
